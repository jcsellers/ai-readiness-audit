"""The 0-100 score and the issues behind it, each with the reason a buyer reads.

Only what decides whether AI search and assistants can find, read and cite a
site counts. Blocking training crawlers is a policy choice: it is reported,
never scored.
"""

from __future__ import annotations

from typing import Any

from ai_readiness_audit.models import Issue, PageFacts
from ai_readiness_audit.page import needs_javascript

# (points, what earns them); they add up to 100.
WEIGHTS = {
    "search_crawlers": 25,  # AI search and answer crawlers may read the home page
    "readable": 15,  # the content is in the HTML, not built by JavaScript
    "indexable": 10,  # no noindex
    "structured_data": 15,  # schema.org JSON-LD (10), with an Organization or WebSite (5)
    "llms_txt": 10,  # found (6) and well formed (4)
    "sitemap": 10,  # found (6), listed in robots.txt (2), dated within a year (2)
    "title_description": 10,  # a title (5) and meta description (5) of useful length
    "canonical_lang": 5,  # canonical (3) and lang (2)
}
IDENTITY_TYPES = {"organization", "corporation", "localbusiness", "website", "store", "onlinestore", "brand"}


def grade(score: int) -> str:
    return "A" if score >= 90 else "B" if score >= 75 else "C" if score >= 60 else "D" if score >= 40 else "F"


def assess(
    search: str,
    blocked: list[str],
    facts: PageFacts,
    llms: dict[str, Any] | None,
    sitemap: dict[str, Any] | None,
) -> tuple[int, list[Issue]]:
    points = 0
    issues: list[Issue] = []

    if search == "open":
        points += WEIGHTS["search_crawlers"]
    else:
        names = ", ".join(blocked[:6])
        severity = "high" if search == "blocked" else "medium"
        points += 0 if search == "blocked" else WEIGHTS["search_crawlers"] // 2
        issues.append(
            Issue(severity, "ai_search_blocked", f"robots.txt blocks AI search crawlers: {names}",
                  "Allow the search and user crawlers (OAI-SearchBot, ChatGPT-User, Claude-SearchBot, "
                  "PerplexityBot) if you want to appear in AI answers; training bots can stay blocked.")
        )  # fmt: skip

    if needs_javascript(facts):
        issues.append(
            Issue("high", "needs_javascript",
                  f"only {facts.text_chars} characters of text without JavaScript",
                  "Most AI crawlers do not run JavaScript: render the main content on the server "
                  "(server-side rendering or static generation).")
        )  # fmt: skip
    else:
        points += WEIGHTS["readable"]

    if facts.noindex:
        issues.append(
            Issue("high", "noindex", "the home page asks not to be indexed (noindex)",
                  "Remove noindex from the meta robots tag or X-Robots-Tag header.")
        )  # fmt: skip
    else:
        points += WEIGHTS["indexable"]

    types = {t.lower() for t in facts.schema_types}
    if types:
        points += 10
    else:
        issues.append(
            Issue("medium", "no_structured_data", "no schema.org structured data (JSON-LD)",
                  "Add JSON-LD for your Organization and WebSite, and for products or articles.")
        )  # fmt: skip
    if types & IDENTITY_TYPES:
        points += 5
    elif types:
        issues.append(
            Issue("low", "no_organization", "structured data has no Organization or WebSite",
                  "Add an Organization block with your name, logo and sameAs links.")
        )  # fmt: skip

    if llms and llms.get("found"):
        points += 6 + (4 if llms.get("valid") else 0)
        if not llms.get("valid"):
            issues.append(
                Issue("low", "llms_txt_problems", "llms.txt: " + "; ".join(llms.get("problems", [])),
                      "Follow llmstxt.org: an H1 title, a > summary, then ## sections of links.")
            )  # fmt: skip
    else:
        issues.append(
            Issue("low", "no_llms_txt", "no llms.txt",
                  "Add /llms.txt: a short Markdown guide to your key pages for AI assistants.")
        )  # fmt: skip

    if sitemap and sitemap.get("found"):
        points += 6
        points += 2 if sitemap.get("listed_in_robots_txt") else 0
        dated = sitemap.get("newest_lastmod") is not None and not any(
            "year old" in p for p in sitemap.get("problems", [])
        )
        points += 2 if dated else 0
        if sitemap.get("problems"):
            issues.append(
                Issue("low", "sitemap_problems", "sitemap: " + "; ".join(sitemap["problems"]),
                      "Keep the sitemap current with lastmod dates, and list it in robots.txt.")
            )  # fmt: skip
    else:
        issues.append(
            Issue("medium", "no_sitemap", "no readable sitemap",
                  "Publish /sitemap.xml and add a Sitemap: line to robots.txt.")
        )  # fmt: skip

    title_ok = facts.title is not None and 10 <= len(facts.title) <= 70
    description_ok = facts.description is not None and 50 <= len(facts.description) <= 170
    points += (5 if title_ok else 0) + (5 if description_ok else 0)
    if not title_ok:
        issues.append(
            Issue("medium", "title", "the title is missing or not 10-70 characters",
                  "Write a specific title of 10-70 characters.")
        )  # fmt: skip
    if not description_ok:
        issues.append(
            Issue("medium", "meta_description", "the meta description is missing or not 50-170 characters",
                  "Write a 50-170 character description: assistants often quote it.")
        )  # fmt: skip

    points += (3 if facts.canonical else 0) + (2 if facts.language else 0)
    if not facts.canonical:
        issues.append(Issue("low", "canonical", "no canonical link", 'Add <link rel="canonical">.'))
    if not facts.language:
        issues.append(Issue("low", "language", "no lang on <html>", 'Add <html lang="en"> (or yours).'))

    order = {"high": 0, "medium": 1, "low": 2}
    return min(points, 100), sorted(issues, key=lambda i: order[i.severity])
