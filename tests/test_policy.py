"""The access policy, stated as invariants over the source.

If one fails, the fix is almost never to edit the test: re-read "The rule that
is not negotiable" in CLAUDE.md.
"""

from __future__ import annotations

import io
import tokenize
from pathlib import Path

import httpx
import pytest

from ai_readiness_audit.http import make_client

SRC = Path(__file__).resolve().parents[1] / "src" / "ai_readiness_audit"
FORBIDDEN = [
    "create_proxy_configuration",
    "proxy=",
    "proxies=",
    "captcha",
    "playwright",
    "selenium",
    "undetected",
    "fake_useragent",
    "cloudscraper",
]


def _code_only(path: Path) -> str:
    tokens = tokenize.generate_tokens(io.StringIO(path.read_text()).readline)
    return " ".join(t.string for t in tokens if t.type not in (tokenize.COMMENT, tokenize.STRING)).lower()


@pytest.mark.parametrize("needle", FORBIDDEN)
def test_no_circumvention_tooling_in_src(needle: str) -> None:
    offenders = [p.name for p in SRC.rglob("*.py") if needle.replace("=", " =") in _code_only(p)]
    assert offenders == [], f"{needle!r} appears in {offenders}; see CLAUDE.md"


async def test_the_client_has_no_proxy_and_one_fixed_identity() -> None:
    async with make_client() as client:
        assert not client.cookies
        assert client.trust_env is False, "environment proxies would be honoured"
        assert getattr(client, "_mounts", {}) == {}, "a proxy mount was configured"


def test_only_http_py_sends_requests() -> None:
    senders = [
        p.relative_to(SRC).as_posix()
        for p in SRC.rglob("*.py")
        if any(
            call in _code_only(p)
            for call in (
                "client . get (",
                "client . post (",
                "client . stream (",
                "httpx . get (",
                "httpx . post (",
            )
        )
    ]
    assert senders == ["http.py"]


def test_robots_txt_is_checked_before_any_page() -> None:
    """run.py must ask for a site's robots.txt before fetching from it."""
    code = _code_only(SRC / "run.py")
    body = code[code.index("async def check (") :]
    assert body.index("reader . robots (") < body.index("reader . fetch (")


def test_llms_txt_and_the_sitemap_are_checked_against_robots_first() -> None:
    code = _code_only(SRC / "run.py")
    for name in ("async def _llms (", "async def _sitemap ("):
        body = code[code.index(name) :]
        assert body.index("robots . allows ( url )") < body.index("reader . fetch ( url")


def test_we_never_send_another_crawlers_name() -> None:
    """AI crawlers are judged from robots.txt alone; asking under their name would be a disguise."""
    for path in SRC.rglob("*.py"):
        code = _code_only(path)
        if path.name != "http.py":
            assert "user_agent" not in code and "headers =" not in code, path.name


async def test_the_client_refuses_cookies() -> None:
    """No cookies: the client is built with a jar that accepts none (this replaces a ban on cookies=)."""
    async with make_client() as client:
        client.cookies.extract_cookies(
            httpx.Response(
                200,
                headers={"set-cookie": "a=b; Path=/"},
                request=httpx.Request("GET", "https://a.test/"),
            )
        )
        assert not client.cookies
