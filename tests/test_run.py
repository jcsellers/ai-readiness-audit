"""Whole runs against fakes: what is delivered, what is charged, and what is refused."""

from __future__ import annotations

from datetime import date

import pytest

from ai_readiness_audit.http import Page
from ai_readiness_audit.models import InputError, Status
from ai_readiness_audit.run import SITE_EVENT, RunInput, parse_input, run
from tests.helpers import APP_SHELL, ROBOTS, FakeReader, FakeSink, acme, page

TODAY = date(2026, 12, 6)


async def go(params: RunInput, reader: FakeReader, sink: FakeSink, **kw: object):
    return await run(params, reader, sink, lambda: "2026-12-06T12:00:00+00:00", lambda: TODAY, **kw)  # type: ignore[arg-type]


async def test_a_site_is_audited_scored_and_charged_once() -> None:
    reader = FakeReader(acme(), {"https://acme.test": ROBOTS})
    sink = FakeSink()
    summary = await go(parse_input({"websites": ["acme.test"]}), reader, sink)
    row = sink.rows[0]
    assert row["status"] == "ok" and sink.charged == 1 and summary.charged == 1
    assert row["ai_crawlers"]["GPTBot"] == "blocked" and row["ai_crawlers"]["OAI-SearchBot"] == "allowed"
    assert row["ai_search_access"] == "open" and row["ai_training_access"] == "partly_blocked"
    assert row["blocked_crawlers"] == ["GPTBot", "CCBot"]
    assert row["named_in_robots_txt"] == ["*", "GPTBot", "CCBot"]
    assert row["llms_txt"]["valid"] and row["llms_txt"]["links"] == 2
    assert row["sitemap"]["entries"] == 2 and row["sitemap"]["listed_in_robots_txt"]
    assert row["schema_types"] == ["Organization", "WebSite"]
    assert row["needs_javascript"] is False and row["noindex"] is False
    assert row["score"] == 100 and row["grade"] == "A" and row["issues"] == []
    assert summary.status_line().startswith("1 of 1 websites audited (average score 100; 0 block")
    assert reader.fetched == [
        "https://acme.test/",
        "https://acme.test/llms.txt",
        "https://acme.test/sitemap.xml",
    ]


async def test_blocking_training_crawlers_does_not_cost_points_but_blocking_search_does() -> None:
    closed = "User-agent: OAI-SearchBot\nDisallow: /\n\nUser-agent: PerplexityBot\nDisallow: /\n"
    reader = FakeReader(acme(), {"https://acme.test": closed})
    sink = FakeSink()
    await go(parse_input({"websites": ["acme.test"]}), reader, sink)
    row = sink.rows[0]
    assert row["ai_search_access"] == "partly_blocked"
    assert row["issues"][0]["code"] == "ai_search_blocked" and "OAI-SearchBot" in row["issues"][0]["message"]
    assert row["score"] < 100


async def test_a_javascript_app_shell_is_flagged() -> None:
    pages = {"https://app.test/": page(APP_SHELL, "https://app.test/")}
    sink = FakeSink()
    await go(parse_input({"websites": ["app.test"]}), FakeReader(pages), sink)
    row = sink.rows[0]
    assert row["needs_javascript"] is True and row["issues"][0]["code"] == "needs_javascript"
    assert row["robots_txt"] == "missing" and row["llms_txt"]["found"] is False
    assert {i["code"] for i in row["issues"]} >= {"no_llms_txt", "no_sitemap", "no_structured_data"}


async def test_noindex_in_the_header_counts() -> None:
    pages = acme()
    pages["https://acme.test/"] = page(
        pages["https://acme.test/"].text, "https://acme.test/", {"x-robots-tag": "noindex"}
    )
    sink = FakeSink()
    await go(parse_input({"websites": ["acme.test"]}), FakeReader(pages, {"https://acme.test": ROBOTS}), sink)
    assert sink.rows[0]["noindex"] is True and sink.rows[0]["issues"][0]["code"] == "noindex"


async def test_a_site_closed_to_bots_still_shows_its_ai_rules_and_is_free() -> None:
    reader = FakeReader(acme(), {"https://acme.test": "User-agent: *\nDisallow: /\n"})
    sink = FakeSink()
    summary = await go(parse_input({"websites": ["acme.test"]}), reader, sink)
    row = sink.rows[0]
    assert row["status"] == "disallowed_by_robots" and sink.charged == 0 and summary.charged == 0
    assert row["ai_search_access"] == "blocked" and row["score"] is None
    assert reader.fetched == [], "nothing is read once robots.txt says no"


async def test_llms_txt_and_sitemap_closed_by_robots_are_not_read() -> None:
    rules = "User-agent: *\nDisallow: /llms.txt\nDisallow: /sitemap.xml\n"
    reader = FakeReader(acme(), {"https://acme.test": rules})
    sink = FakeSink()
    await go(parse_input({"websites": ["acme.test"]}), reader, sink)
    assert reader.fetched == ["https://acme.test/"]
    assert "not checked" in sink.rows[0]["llms_txt"]["problems"][0]


@pytest.mark.parametrize(
    ("failure", "status"),
    [
        (Page(Status.BLOCKED, "HTTP 403: the site refused automated access", 403), "blocked"),
        (Page(Status.UNREACHABLE, "HTTP 503: the site had a server error", 503), "unreachable"),
    ],
)
async def test_a_refusal_or_failure_is_reported_unbilled(failure: Page, status: str) -> None:
    sink = FakeSink()
    await go(parse_input({"websites": ["acme.test"]}), FakeReader({"https://acme.test/": failure}), sink)
    assert sink.rows[0]["status"] == status and sink.charged == 0
    assert sink.rows[0]["reason"].endswith("not charged")


async def test_unreadable_robots_txt_means_nothing_is_read() -> None:
    reader = FakeReader(acme(), {"https://acme.test": None})
    sink = FakeSink()
    await go(parse_input({"websites": ["acme.test"]}), reader, sink)
    assert sink.rows[0]["status"] == "unreachable" and reader.fetched == [] and sink.charged == 0


async def test_a_redirect_to_another_host_is_judged_by_that_hosts_robots_txt() -> None:
    pages = {"https://old.test/": page(acme()["https://acme.test/"].text, "https://new.test/")}
    reader = FakeReader(pages, {"https://new.test": "User-agent: *\nDisallow: /\n"})
    sink = FakeSink()
    await go(parse_input({"websites": ["old.test"]}), reader, sink)
    assert sink.rows[0]["status"] == "disallowed_by_robots" and sink.charged == 0


async def test_the_spending_limit_stops_the_run_and_the_rest_are_not_reached() -> None:
    reader = FakeReader(
        {
            **acme(),
            "https://b.test/": page("x", "https://b.test/"),
            "https://c.test/": page("y", "https://c.test/"),
        }
    )
    sink = FakeSink(budget=1)
    summary = await go(
        parse_input({"websites": ["acme.test", "b.test", "c.test"]}), reader, sink, concurrency=1
    )
    assert sink.charged == 1 and summary.limit_reached
    assert [w["status"] for w in summary.websites] == ["ok", "not_reached", "not_reached"]
    assert "stopped at your spending limit" in summary.status_line()


async def test_no_time_left_means_not_reached() -> None:
    sink = FakeSink()
    summary = await go(
        parse_input({"websites": ["acme.test"]}), FakeReader(acme()), sink, time_left=lambda: 1.0
    )
    assert summary.websites[0]["status"] == "not_reached" and sink.rows == []


async def test_options_skip_llms_txt_and_the_sitemap() -> None:
    reader = FakeReader(acme(), {"https://acme.test": ROBOTS})
    sink = FakeSink()
    await go(
        parse_input({"websites": ["acme.test"], "checkLlmsTxt": False, "checkSitemap": False}), reader, sink
    )
    assert reader.fetched == ["https://acme.test/"]


def test_input_is_checked_and_normalised() -> None:
    params = parse_input(
        {"websites": ["Acme.test/about", {"url": "https://www.acme.test"}, "ftp://x.test", "not a site", ""]}
    )
    assert params.websites == ["https://acme.test/"]
    assert params.duplicates == ["https://www.acme.test"]
    assert params.skipped_inputs == ["ftp://x.test", "not a site"]
    with pytest.raises(InputError):
        parse_input({"websites": []})
    with pytest.raises(InputError):
        parse_input({"websites": "acme.test"})
    with pytest.raises(InputError):
        parse_input({"websites": [f"s{i}.test" for i in range(2001)]})
    assert SITE_EVENT == "site"
