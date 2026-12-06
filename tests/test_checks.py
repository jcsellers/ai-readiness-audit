"""Page reading, llms.txt, sitemaps and the score, one piece at a time."""

from __future__ import annotations

from datetime import date

from protego import Protego

from ai_readiness_audit import crawlers
from ai_readiness_audit.files import llms_report, sitemap_report
from ai_readiness_audit.http import Robots
from ai_readiness_audit.models import PageFacts
from ai_readiness_audit.page import needs_javascript, read_page
from ai_readiness_audit.score import WEIGHTS, assess, grade
from tests.helpers import APP_SHELL, HOME, SITEMAP


def test_the_weights_add_up_to_100() -> None:
    assert sum(WEIGHTS.values()) == 100
    assert [grade(s) for s in (95, 80, 65, 45, 10)] == ["A", "B", "C", "D", "F"]


def test_page_facts_come_from_the_served_html() -> None:
    facts = read_page(HOME)
    assert facts.title == "Acme Tools | Hand tools for makers" and facts.language == "en"
    assert facts.canonical == "https://acme.test/" and facts.h1_count == 1
    assert facts.og_title == "Acme Tools" and facts.og_image == "https://acme.test/og.png"
    assert facts.schema_types == ["Organization", "WebSite"], (
        "@graph and @type lists are read; broken JSON is skipped"
    )
    assert "not text" not in str(facts.text_chars) and facts.text_chars > 500
    shell = read_page(APP_SHELL)
    assert shell.app_shell and needs_javascript(shell)


def test_meta_robots_noindex_and_noai() -> None:
    facts = read_page('<html><head><meta name="robots" content="noindex, noai"></head><body></body></html>')
    assert facts.noindex and facts.noai


def test_llms_txt_problems_are_named() -> None:
    bad = llms_report("https://a.test/llms.txt", "Just some text, no title or links.")
    assert bad["found"] and not bad["valid"] and len(bad["problems"]) == 3
    page = llms_report("https://a.test/llms.txt", "<!DOCTYPE html><html>...")
    assert page["found"] is False and "web page" in page["problems"][0]


def test_sitemaps_are_counted_and_dated() -> None:
    report = sitemap_report("https://a.test/sitemap.xml", SITEMAP, True, date(2026, 12, 6))
    assert report["type"] == "urlset" and report["entries"] == 2 and report["newest_lastmod"] == "2026-11-30"
    assert report["problems"] == []
    old = sitemap_report("https://a.test/s.xml", SITEMAP, False, date(2028, 6, 1))
    assert any("over a year old" in p for p in old["problems"]) and any(
        "Sitemap:" in p for p in old["problems"]
    )
    xml = '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
    xml += "<sitemap><loc>x</loc></sitemap></sitemapindex>"
    index = sitemap_report("https://a.test/s.xml", xml, True, date(2026, 12, 6))
    assert index["type"] == "index" and index["problems"] == [], "an index without dates is normal"
    assert sitemap_report("u", "<html></html>", True, date(2026, 12, 6))["found"] is False
    assert sitemap_report("u", "not xml <", True, date(2026, 12, 6))["found"] is False
    bomb = '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><urlset>&a;</urlset>'
    assert sitemap_report("u", bomb, True, date(2026, 12, 6))["found"] is False, "entities are refused"


def test_crawler_groups_and_wildcards() -> None:
    text = "User-agent: *\nDisallow: /private\n\nUser-agent: ClaudeBot\nUser-agent: GPTBot\nDisallow: /\n"
    robots = Robots(Protego.parse(text), text, True)
    answers = crawlers.access(robots, "https://a.test/")
    assert answers["ClaudeBot"] == answers["GPTBot"] == "blocked" and answers["Claude-SearchBot"] == "allowed"
    assert crawlers.summary(answers, crawlers.SEARCH) == "open"
    assert crawlers.summary({a: "blocked" for a in crawlers.SEARCH}, crawlers.SEARCH) == "blocked"
    assert crawlers.named_agents(text) == ["*", "ClaudeBot", "GPTBot"]
    assert crawlers.access(Robots(None), "https://a.test/")["GPTBot"] == "allowed"


def test_a_bare_page_collects_every_fix() -> None:
    score, issues = assess("blocked", ["OAI-SearchBot"], PageFacts(), None, None)
    assert score == 10, "only 'not noindex' is earned"
    assert issues[0].severity == "high" and [i.severity for i in issues] == sorted(
        (i.severity for i in issues), key=["high", "medium", "low"].index
    )
    llms = {"found": True, "valid": False, "problems": ["x"]}
    sitemap = {
        "found": True,
        "listed_in_robots_txt": False,
        "newest_lastmod": None,
        "problems": ["no lastmod dates"],
    }
    partial, found = assess("open", [], read_page(HOME), llms, sitemap)
    assert partial == 100 - 4 - 2 - 2 and {i.code for i in found} == {"llms_txt_problems", "sitemap_problems"}


def test_unclosed_tags_do_not_hide_the_text() -> None:
    html = "<html><head><title>T</title><meta charset=utf-8><base href='/'>"
    html += "<script>var a = '</div>';</script></head><body><div><p>" + "News of the day. " * 30
    html += "<svg><path d='M0'/></svg><p>More text<wbr>here</body></html>"
    facts = read_page(html)
    assert facts.text_chars > 400 and not needs_javascript(facts)
    head_only = read_page("<html><head><title>Only a title</title></head></html>")
    assert head_only.text_chars == 0, "the title is not body text"
