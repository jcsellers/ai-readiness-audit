"""llms.txt and the sitemap: what each says, and what is wrong with it.

llms.txt follows the llmstxt.org proposal: Markdown, an H1 with the site's
name, an optional blockquote summary, then sections of links. A sitemap is
XML (parsed with defusedxml: it is untrusted input); a sitemap index is
counted, not followed, so one site costs a few requests at most.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

H1 = re.compile(r"^#\s+\S", re.M)
H2 = re.compile(r"^##\s+\S", re.M)
LINK = re.compile(r"\[[^\]]+\]\((https?://[^)\s]+|/[^)\s]*)\)")
SUMMARY = re.compile(r"^>\s*\S", re.M)
LASTMOD = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
STALE_DAYS = 365


def llms_report(url: str, text: str) -> dict[str, Any]:
    """What an llms.txt holds and the problems an assistant reading it would hit."""
    problems: list[str] = []
    stripped = text.lstrip()
    if stripped.lower().startswith(("<!doctype", "<html")):
        return {"found": False, "url": url, "problems": ["the address returns a web page, not an llms.txt"]}
    title = next((line[2:].strip() for line in stripped.splitlines() if line.startswith("# ")), None)
    if not H1.search(text):
        problems.append("no H1 title line (# Site name) at the top")
    if not SUMMARY.search(text):
        problems.append("no summary blockquote (> one line on what the site is)")
    links = LINK.findall(text)
    if not links:
        problems.append("no Markdown links to the pages an assistant should read")
    return {
        "found": True,
        "url": url,
        "bytes": len(text.encode()),
        "title": title,
        "sections": len(H2.findall(text)),
        "links": len(links),
        "valid": not problems,
        "problems": problems,
    }


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def sitemap_report(url: str, text: str, listed: bool, today: date) -> dict[str, Any]:
    """URL count, newest lastmod and problems of one sitemap file (or index)."""
    base: dict[str, Any] = {"found": True, "url": url, "listed_in_robots_txt": listed}
    try:
        root: Any = ElementTree.fromstring(text.encode())
    except (ElementTree.ParseError, DefusedXmlException, ValueError):
        return {**base, "found": False, "problems": ["the sitemap is not valid XML"]}
    kind = _local(str(root.tag))
    if kind not in ("urlset", "sitemapindex"):
        return {**base, "found": False, "problems": [f"not a sitemap (its root element is <{kind}>)"]}
    entries = [child for child in root if _local(str(child.tag)) in ("url", "sitemap")]
    dates: list[date] = []
    for entry in entries:
        for field in entry:
            if _local(str(field.tag)) == "lastmod" and (m := LASTMOD.match((field.text or "").strip())):
                try:
                    dates.append(date(int(m[1]), int(m[2]), int(m[3])))
                except ValueError:
                    pass
    newest = max(dates) if dates else None
    problems: list[str] = []
    if not entries:
        problems.append("the sitemap lists no pages")
    if not listed:
        problems.append("robots.txt does not point to the sitemap (add a Sitemap: line)")
    if entries and newest is None and kind == "urlset":  # an index often has none; its files do
        problems.append("no lastmod dates, so crawlers cannot tell what changed")
    elif newest is not None and (today - newest).days > STALE_DAYS:
        problems.append(f"the newest lastmod is {newest.isoformat()}, over a year old")
    return {
        **base,
        "type": "index" if kind == "sitemapindex" else "urlset",
        "entries": len(entries),
        "newest_lastmod": newest.isoformat() if newest else None,
        "problems": problems,
    }
