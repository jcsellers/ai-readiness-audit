"""The home page's HTML as served, read the way most AI crawlers read it: no JavaScript."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from typing import Any, cast

from ai_readiness_audit.models import PageFacts

INVISIBLE = {"script", "style", "noscript", "template", "svg", "title"}
BODY_START = {"body", "main", "div", "p", "h1", "h2", "article", "section", "header", "nav"}
APP_ROOTS = re.compile(r"^(root|app|__next|__nuxt|svelte|___gatsby|main-app)$", re.I)
MAX_SCHEMA_TYPES = 20


def _types(node: Any, found: list[str]) -> None:
    """schema.org @type values anywhere in a JSON-LD block, @graph included."""
    if isinstance(node, list):
        for item in cast(list[Any], node):
            _types(item, found)
    elif isinstance(node, dict):
        data = cast(dict[str, Any], node)
        kind = data.get("@type")
        for name in cast(list[Any], kind) if isinstance(kind, list) else [kind]:
            if isinstance(name, str) and name and name not in found:
                found.append(name)
        for value in data.values():
            if isinstance(value, dict | list):
                _types(value, found)


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.facts = PageFacts()
        self._hidden: dict[str, int] = {}  # open invisible elements, counted so unclosed tags do not leak
        self._body = False
        self._title: list[str] = []
        self._in_title = False
        self._json_ld: list[str] | None = None
        self.visible = 0
        self._root_id: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k.lower(): (v or "") for k, v in attrs}
        f = self.facts
        if tag == "html" and a.get("lang"):
            f.language = a["lang"].strip()[:20]
        elif tag == "title" and f.title is None:
            self._in_title = True
        elif tag == "meta":
            name = (a.get("name") or a.get("property") or "").lower()
            content = a.get("content", "").strip()
            if name == "description" and f.description is None:
                f.description = content
            elif name in ("robots", "googlebot"):
                words = {w.strip() for w in content.lower().split(",")}
                f.noindex = f.noindex or "noindex" in words or "none" in words
                f.noai = f.noai or bool(words & {"noai", "noimageai"})
            elif name == "og:title" and f.og_title is None:
                f.og_title = content or None
            elif name == "og:image" and f.og_image is None:
                f.og_image = content or None
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split() and f.canonical is None:
            f.canonical = a.get("href", "").strip() or None
        elif tag == "h1":
            f.h1_count += 1
        elif tag == "script":
            f.script_tags += 1
            if "ld+json" in a.get("type", "").lower():
                self._json_ld = []
        elif tag in ("div", "main", "body") and self._root_id is None and a.get("id"):
            self._root_id = a["id"]
            f.app_shell = bool(APP_ROOTS.match(a["id"]))
        if tag in INVISIBLE:
            self._hidden[tag] = self._hidden.get(tag, 0) + 1
        self._body = self._body or tag in BODY_START

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self._in_title:
            self._in_title = False
            self.facts.title = " ".join("".join(self._title).split()) or None
        if tag == "script" and self._json_ld is not None:
            try:
                _types(json.loads("".join(self._json_ld)), self.facts.schema_types)
            except ValueError:
                pass  # a broken block counts as none
            self._json_ld = None
        if self._hidden.get(tag):
            self._hidden[tag] -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title.append(data)
        if self._json_ld is not None:
            self._json_ld.append(data)
            return
        if self._body and not any(self._hidden.values()):
            self.visible += len(" ".join(data.split()))


def read_page(html: str) -> PageFacts:
    reader = _Reader()
    reader.feed(html)
    reader.close()
    facts = reader.facts
    facts.text_chars = reader.visible
    facts.schema_types = facts.schema_types[:MAX_SCHEMA_TYPES]
    return facts


def needs_javascript(facts: PageFacts) -> bool:
    """Too little text without JavaScript for a crawler that does not run it (most AI crawlers)."""
    return facts.text_chars < 200 or (facts.app_shell and facts.text_chars < 600)
