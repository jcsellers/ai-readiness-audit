"""Canned websites for the offline tests."""

from __future__ import annotations

from typing import Any

from protego import Protego

from ai_readiness_audit.http import HTML_TYPES, Page, Robots
from ai_readiness_audit.models import Status

HOME = (
    """<!doctype html><html lang="en"><head><title>Acme Tools | Hand tools for makers</title>
<meta name="description" content="Hand tools for makers, shipped from Ohio since 1990. Free returns.">
<link rel="canonical" href="https://acme.test/">
<meta property="og:title" content="Acme Tools"><meta property="og:image" content="https://acme.test/og.png">
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[
{"@type":"Organization","name":"Acme Tools"},{"@type":["WebSite"],"name":"Acme"}]}</script>
<script type="application/ld+json">{ broken json</script>
<script>window.x = "not text"</script><style>p{}</style>
</head><body><h1>Acme Tools</h1>
<p>"""
    + "Chisels, planes and saws made to last a lifetime. " * 12
    + """</p></body></html>"""
)

APP_SHELL = """<html><head><title>App</title><script src="/app.js"></script></head>
<body><div id="root"></div><noscript>Enable JavaScript</noscript></body></html>"""

LLMS = """# Acme Tools

> Hand tools for makers.

## Products

- [Chisels](https://acme.test/chisels): bench and mortise chisels
- [Planes](/planes)
"""

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://acme.test/</loc><lastmod>2026-11-30</lastmod></url>
<url><loc>https://acme.test/chisels</loc><lastmod>2026-10-01T10:00:00+00:00</lastmod></url>
</urlset>"""

ROBOTS = """User-agent: *
Allow: /

User-agent: GPTBot
Disallow: /

User-agent: CCBot
Disallow: /

Sitemap: https://acme.test/sitemap.xml
"""


def page(text: str, url: str, headers: dict[str, str] | None = None) -> Page:
    return Page(Status.OK, "", 200, text, url, headers or {})


def acme() -> dict[str, Page]:
    return {
        "https://acme.test/": page(HOME, "https://acme.test/"),
        "https://acme.test/llms.txt": page(LLMS, "https://acme.test/llms.txt"),
        "https://acme.test/sitemap.xml": page(SITEMAP, "https://acme.test/sitemap.xml"),
    }


class FakeReader:
    def __init__(self, pages: dict[str, Page], robots: dict[str, str | None] | None = None) -> None:
        self.pages = pages
        self.robots_txt = robots or {}
        self.fetched: list[str] = []
        self.robots_asked: list[str] = []

    async def robots(self, origin: str) -> Robots | None:
        self.robots_asked.append(origin)
        if origin in self.robots_txt and self.robots_txt[origin] is None:
            return None
        text = self.robots_txt.get(origin)
        if text is None:
            return Robots(None)
        return Robots(Protego.parse(text), text, found=True)

    async def fetch(self, url: str, kinds: tuple[str, ...] = HTML_TYPES) -> Page:
        self.fetched.append(url)
        return self.pages.get(url, Page(Status.NOT_FOUND, "HTTP 404: no such page", 404))


class FakeSink:
    def __init__(self, budget: int | None = None) -> None:
        self.rows: list[dict[str, Any]] = []
        self.charged = 0
        self.budget = budget

    async def push(self, rows: list[dict[str, Any]], event: str | None) -> tuple[int, bool]:
        if event is None:
            self.rows += rows
            return len(rows), False
        if self.budget is not None and self.charged + len(rows) > self.budget:
            return 0, True
        self.rows += rows
        self.charged += len(rows)
        return len(rows), False
