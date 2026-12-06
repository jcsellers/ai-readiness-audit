"""Platform-independent orchestration of one actor run.

``main.py`` wires this to the Apify SDK; tests wire it to in-memory fakes, so
the billing rules are tested without a platform.

Billing rules (the promise in the README; change both together):

* ``site``: one per website row delivered with status ``ok`` (its home page
  was read and audited).
* Never charged: websites that are blocked, closed to bots by robots.txt,
  missing, failing or not web pages; the same website listed twice; websites
  not reached before the run's time or spending limit. Those rows still carry
  what robots.txt says about AI crawlers when it could be read.

Per website: robots.txt (always), then only what it lets us read: the home
page, /llms.txt and one sitemap file. At most four requests per site.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol, cast
from urllib.parse import urljoin, urlsplit

from ai_readiness_audit import crawlers
from ai_readiness_audit.deadline import RESERVE_SECONDS, TIMEOUT_REASON
from ai_readiness_audit.files import llms_report, sitemap_report
from ai_readiness_audit.http import HTML_TYPES, TEXT_TYPES, XML_TYPES, Page, Robots
from ai_readiness_audit.models import InputError, PageFacts, SiteRow, Status
from ai_readiness_audit.page import needs_javascript, read_page
from ai_readiness_audit.score import assess, grade

SITE_EVENT = "site"
MAX_WEBSITES = 2000
CONCURRENCY = 8
LIMIT_REASON = "not checked: the run reached your spending limit"


@dataclass(frozen=True)
class RunInput:
    websites: list[str]
    check_llms_txt: bool = True
    check_sitemap: bool = True
    skipped_inputs: list[str] = field(default_factory=lambda: [])
    duplicates: list[str] = field(default_factory=lambda: [])


def normalize_website(raw: str) -> str | None:
    """The home page URL for ``raw`` (a domain or any page on the site), or None."""
    text = raw.strip()
    if re.match(r"^[a-z][a-z0-9+.-]*://", text, re.I) and not re.match(r"^https?://", text, re.I):
        return None
    if not re.match(r"^https?://", text, re.I):
        text = "https://" + text
    parts = urlsplit(text)
    host = (parts.hostname or "").lower()
    if not host or "." not in host or " " in text or "@" in parts.netloc:
        return None
    return f"{parts.scheme.lower()}://{host}{':' + str(parts.port) if parts.port else ''}/"


def site_key(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def parse_input(raw: Any) -> RunInput:
    data = cast(dict[str, Any], raw) if isinstance(raw, dict) else {}
    entries: Any = data.get("websites", [])
    if not isinstance(entries, list):
        raise InputError('"websites" must be a list of domains or web addresses.')
    websites: list[str] = []
    seen: set[str] = set()
    skipped: list[str] = []
    duplicates: list[str] = []
    for item in cast(list[object], entries):
        value = cast(dict[str, object], item).get("url") if isinstance(item, dict) else item
        if not isinstance(value, str) or not value.strip():
            continue
        url = normalize_website(value)
        if url is None:
            skipped.append(value)
        elif site_key(url) in seen:
            duplicates.append(value)
        else:
            seen.add(site_key(url))
            websites.append(url)
    if not websites:
        raise InputError('Add at least one website to "websites", for example stripe.com.')
    if len(websites) > MAX_WEBSITES:
        raise InputError(f"At most {MAX_WEBSITES} websites per run; split the list across runs or tasks.")
    llms = data.get("checkLlmsTxt", True)
    sitemap = data.get("checkSitemap", True)
    return RunInput(websites, llms is not False, sitemap is not False, skipped, duplicates)


class Reader(Protocol):
    async def robots(self, origin: str) -> Robots | None: ...
    async def fetch(self, url: str, kinds: tuple[str, ...] = HTML_TYPES) -> Page: ...


class Sink(Protocol):
    async def push(self, rows: list[dict[str, Any]], event: str | None) -> tuple[int, bool]: ...


@dataclass
class Audit:
    """Everything learned about one site, filled in as far as access allowed."""

    url: str
    status: Status = Status.OK
    reason: str = ""
    final_url: str | None = None
    robots: Robots | None = None
    answers: dict[str, str] = field(default_factory=lambda: {})
    facts: PageFacts | None = None
    llms: dict[str, Any] | None = None
    sitemap: dict[str, Any] | None = None


def _row(audit: Audit, now: str) -> SiteRow:
    robots = audit.robots
    answers = audit.answers
    facts = audit.facts
    search = crawlers.summary(answers, crawlers.SEARCH) if answers else None
    blocked = [a for a, v in answers.items() if v == "blocked"]
    score: int | None = None
    issues: list[dict[str, str]] = []
    if audit.status is Status.OK and facts is not None and search is not None:
        value, found = assess(
            search, [a for a in blocked if a in crawlers.SEARCH], facts, audit.llms, audit.sitemap
        )
        score, issues = value, [i.to_dict() for i in found]
    return SiteRow(
        website=origin(audit.url),
        domain=site_key(audit.url),
        status=audit.status.value,
        reason=audit.reason or None,
        final_url=audit.final_url,
        score=score,
        grade=grade(score) if score is not None else None,
        ai_search_access=search,
        ai_training_access=crawlers.summary(answers, crawlers.TRAINING) if answers else None,
        ai_crawlers=answers,
        blocked_crawlers=blocked,
        named_in_robots_txt=crawlers.named_agents(robots.text) if robots else [],
        robots_txt="unreadable" if robots is None else "found" if robots.found else "missing",
        llms_txt=audit.llms,
        sitemap=audit.sitemap,
        title=facts.title if facts else None,
        title_length=len(facts.title) if facts and facts.title else None,
        meta_description=facts.description if facts else None,
        description_length=len(facts.description) if facts and facts.description else None,
        canonical=facts.canonical if facts else None,
        language=facts.language if facts else None,
        h1_count=facts.h1_count if facts else None,
        noindex=facts.noindex if facts else None,
        noai_meta=facts.noai if facts else None,
        og_title=facts.og_title if facts else None,
        og_image=facts.og_image if facts else None,
        schema_types=facts.schema_types if facts else [],
        text_chars=facts.text_chars if facts else None,
        needs_javascript=needs_javascript(facts) if facts else None,
        issues=issues,
        checked_at=now,
    )


async def _llms(reader: Reader, robots: Robots, base: str) -> dict[str, Any]:
    url = urljoin(base, "/llms.txt")
    if not robots.allows(url):
        return {"found": False, "url": url, "problems": ["not checked: robots.txt disallows it for bots"]}
    page = await reader.fetch(url, TEXT_TYPES + HTML_TYPES)
    if page.status is not Status.OK:
        return {"found": False, "url": url, "problems": []}
    return llms_report(page.final_url or url, page.text)


async def _sitemap(reader: Reader, robots: Robots, base: str, today: date) -> dict[str, Any]:
    listed = [u for u in robots.sitemaps() if u.startswith(("http://", "https://"))]
    url = listed[0] if listed else urljoin(base, "/sitemap.xml")
    if not robots.allows(url):
        return {"found": False, "url": url, "problems": ["not checked: robots.txt disallows it for bots"]}
    page = await reader.fetch(url, XML_TYPES + TEXT_TYPES + HTML_TYPES)
    if page.status is not Status.OK:
        return {"found": False, "url": url, "listed_in_robots_txt": bool(listed), "problems": []}
    return sitemap_report(page.final_url or url, page.text, bool(listed), today)


async def check(params: RunInput, url: str, reader: Reader, today: date) -> Audit:
    audit = Audit(url)
    robots = await reader.robots(origin(url))
    audit.robots = robots
    if robots is None:
        audit.status = Status.UNREACHABLE
        audit.reason = "robots.txt could not be read (the site may be down); nothing was read or charged"
        return audit
    audit.answers = crawlers.access(robots, url)
    if not robots.allows(url):
        audit.status = Status.DISALLOWED
        audit.reason = "robots.txt asks bots not to read the home page; AI crawler rules shown; not charged"
        return audit
    home = await reader.fetch(url)
    audit.final_url = home.final_url or None
    if home.status is not Status.OK:
        audit.status, audit.reason = home.status, home.reason + "; not charged"
        return audit
    final = home.final_url or url
    if origin(final) != origin(url):  # moved to another host: that host's robots.txt decides
        robots = await reader.robots(origin(final))
        if robots is None or not robots.allows(final):
            audit.status = Status.DISALLOWED
            audit.reason = f"redirected to {origin(final)}, whose robots.txt does not let bots read it"
            return audit
        audit.robots, audit.answers = robots, crawlers.access(robots, final)
    facts = read_page(home.text)
    header = (home.headers or {}).get("x-robots-tag", "").lower()
    facts.noindex = facts.noindex or "noindex" in header or "none" in header.split(",")
    facts.noai = facts.noai or "noai" in header
    audit.facts = facts
    if params.check_llms_txt:
        audit.llms = await _llms(reader, robots, final)
    if params.check_sitemap:
        audit.sitemap = await _sitemap(reader, robots, final, today)
    return audit


@dataclass
class Summary:
    websites: list[dict[str, Any]] = field(default_factory=lambda: [])
    charged: int = 0
    limit_reached: bool = False
    skipped_inputs: list[str] = field(default_factory=lambda: [])
    duplicates: list[str] = field(default_factory=lambda: [])

    def count(self, status: Status) -> int:
        return sum(1 for s in self.websites if s["status"] == status.value)

    def status_line(self) -> str:
        total = len(self.websites)
        read = [s for s in self.websites if s["status"] == Status.OK.value]
        parts = [f"{len(read)} of {total} websites audited"]
        if read:
            average = round(sum(int(s["score"]) for s in read) / len(read))
            closed = sum(1 for s in read if s.get("ai_search_access") != "open")
            parts[0] += f" (average score {average}; {closed} block AI search crawlers)"
        failed = total - len(read) - self.count(Status.NOT_REACHED)
        if failed:
            parts.append(f"{failed} could not be read (not charged; see the SUMMARY)")
        if self.limit_reached:
            parts.append("stopped at your spending limit")
        elif self.count(Status.NOT_REACHED):
            parts.append(f"{self.count(Status.NOT_REACHED)} not reached before the time limit")
        if self.duplicates:
            parts.append(f"{len(self.duplicates)} duplicate(s) skipped")
        if self.skipped_inputs:
            parts.append(f"{len(self.skipped_inputs)} input(s) were not web addresses")
        return "; ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status_line(),
            "charged_websites": self.charged,
            "limit_reached": self.limit_reached,
            "skipped_inputs": self.skipped_inputs,
            "duplicates": self.duplicates,
            "websites": self.websites,
        }


def _entry(row: SiteRow) -> dict[str, Any]:
    return {
        "website": row.website,
        "status": row.status,
        "reason": row.reason,
        "score": row.score,
        "ai_search_access": row.ai_search_access,
    }


async def run(
    params: RunInput,
    reader: Reader,
    sink: Sink,
    now: Callable[[], str],
    today: Callable[[], date],
    time_left: Callable[[], float] | None = None,
    concurrency: int = CONCURRENCY,
) -> Summary:
    summary = Summary(skipped_inputs=params.skipped_inputs, duplicates=params.duplicates)
    gate = asyncio.Semaphore(concurrency)
    results: dict[int, dict[str, Any]] = {}

    def not_reached(url: str, reason: str) -> dict[str, Any]:
        return {"website": origin(url), "status": Status.NOT_REACHED.value, "reason": reason}

    async def one(index: int, url: str) -> None:
        async with gate:
            if summary.limit_reached or (time_left is not None and time_left() < RESERVE_SECONDS):
                results[index] = not_reached(url, LIMIT_REASON if summary.limit_reached else TIMEOUT_REASON)
                return
            row = _row(await check(params, url, reader, today()), now())
            billed = row.status == Status.OK.value
            delivered, limit = await sink.push([row.to_dict()], SITE_EVENT if billed else None)
            if limit and not delivered:
                summary.limit_reached = True
                results[index] = not_reached(url, LIMIT_REASON)
                return
            summary.charged += delivered if billed else 0
            results[index] = _entry(row)

    await asyncio.gather(*(one(i, u) for i, u in enumerate(params.websites)))
    summary.websites = [results[i] for i in range(len(params.websites))]
    return summary
