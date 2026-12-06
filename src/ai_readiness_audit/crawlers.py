"""What a site's robots.txt tells AI crawlers.

Read from the site's own robots.txt only: we never send a request under
another crawler's name (that would be a disguised identity). Each crawler's
answer is what RFC 9309 gives its user-agent token for the home page: its own
group if the file names it, otherwise the ``*`` group.

Search and answer crawlers fetch pages so an assistant can cite them; training
crawlers collect text for models. Blocking training is a site's policy choice
and does not lower the score; blocking search crawlers keeps the site out of
AI answers, and does.
"""

from __future__ import annotations

import re

from ai_readiness_audit.http import Robots

# Tokens as each company documents them (December 2026).
SEARCH = (
    "OAI-SearchBot",  # ChatGPT search
    "ChatGPT-User",  # ChatGPT fetching a page a user asked about
    "Claude-SearchBot",
    "Claude-User",
    "PerplexityBot",
    "Perplexity-User",
    "DuckAssistBot",
    "MistralAI-User",
    "Googlebot",  # Google Search, AI Overviews and AI Mode
    "Bingbot",  # Bing, which grounds Microsoft Copilot
)
TRAINING = (
    "GPTBot",
    "ClaudeBot",
    "anthropic-ai",
    "Google-Extended",
    "Applebot-Extended",
    "CCBot",
    "Meta-ExternalAgent",
    "Bytespider",
    "Amazonbot",
    "cohere-training-data-crawler",
)
GROUP_LINE = re.compile(r"^\s*user-agent\s*:\s*(\S+)", re.I | re.M)


def named_agents(text: str) -> list[str]:
    """Every user-agent token the file gives its own group, as written, in order."""
    return list(dict.fromkeys(m.group(1) for m in GROUP_LINE.finditer(text)))


def access(robots: Robots, url: str) -> dict[str, str]:
    """Each AI crawler's answer for ``url``: "allowed" or "blocked"."""
    return {agent: "allowed" if robots.allows(url, agent) else "blocked" for agent in SEARCH + TRAINING}


def summary(answers: dict[str, str], group: tuple[str, ...]) -> str:
    """ "open", "blocked" (every crawler in the group) or "partly_blocked"."""
    blocked = [a for a in group if answers.get(a) == "blocked"]
    if not blocked:
        return "open"
    return "blocked" if len(blocked) == len(group) else "partly_blocked"
