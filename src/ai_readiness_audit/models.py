"""Shared types. Field names on ``SiteRow`` are the dataset's public contract."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class InputError(ValueError):
    """The buyer's input cannot be run; the message is shown to them verbatim."""


class Status(StrEnum):
    OK = "ok"  # the home page was read and audited; the only billed status
    BLOCKED = "blocked"  # 401/403 or a bot challenge to our honest User-Agent
    DISALLOWED = "disallowed_by_robots"
    NOT_FOUND = "not_found"
    RATE_LIMITED = "rate_limited"
    UNREACHABLE = "unreachable"  # no answer, a server error, or robots.txt could not be read
    NOT_HTML = "not_html"
    NOT_REACHED = "not_reached"  # the run's time or spending limit came first


@dataclass
class Issue:
    """One thing to fix, most important first in a row's ``issues``."""

    severity: str  # "high", "medium" or "low"
    code: str
    message: str
    fix: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass
class PageFacts:
    """What the home page's HTML says, as served (no JavaScript is run)."""

    title: str | None = None
    description: str | None = None
    canonical: str | None = None
    language: str | None = None
    h1_count: int = 0
    noindex: bool = False
    noai: bool = False  # meta robots noai / noimageai
    og_title: str | None = None
    og_image: str | None = None
    schema_types: list[str] = field(default_factory=lambda: [])
    text_chars: int = 0  # visible text without running JavaScript
    script_tags: int = 0
    app_shell: bool = False  # an empty root element a JavaScript app fills in


@dataclass(frozen=True)
class SiteRow:
    website: str
    domain: str
    status: str
    reason: str | None
    final_url: str | None
    score: int | None
    grade: str | None
    ai_search_access: str | None  # "open", "partly_blocked", "blocked"
    ai_training_access: str | None
    ai_crawlers: dict[str, str]
    blocked_crawlers: list[str]
    named_in_robots_txt: list[str]
    robots_txt: str  # "found", "missing", "unreadable"
    llms_txt: dict[str, Any] | None
    sitemap: dict[str, Any] | None
    title: str | None
    title_length: int | None
    meta_description: str | None
    description_length: int | None
    canonical: str | None
    language: str | None
    h1_count: int | None
    noindex: bool | None
    noai_meta: bool | None
    og_title: str | None
    og_image: str | None
    schema_types: list[str]
    text_chars: int | None
    needs_javascript: bool | None
    issues: list[dict[str, str]]
    checked_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
