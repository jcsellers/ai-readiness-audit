from __future__ import annotations

from collections.abc import Callable

import httpx
import pytest

from ai_readiness_audit.http import USER_AGENT, fetch, make_client, robots_for
from ai_readiness_audit.models import Status


async def no_sleep(_: float) -> None:
    return None


def client(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return make_client(transport=httpx.MockTransport(handler))


async def test_pages_are_read_as_ourselves_and_cookies_are_refused() -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(
            200,
            html="<p>hi</p>",
            headers={"set-cookie": "session=abc; Path=/", "server": "nginx"},
        )

    async with client(handler) as c:
        first = await fetch(c, "https://a.test/", no_sleep)
        await fetch(c, "https://a.test/contact", no_sleep)
        assert not c.cookies
    assert first.status is Status.OK and first.headers == {
        "content-type": "text/html; charset=utf-8",
        "content-length": "9",
        "server": "nginx",
    }
    assert [r.headers["user-agent"] for r in seen] == [USER_AGENT, USER_AGENT]
    assert "cookie" not in seen[1].headers, "a cookie the site set is never sent back"


@pytest.mark.parametrize(
    ("code", "status"),
    [
        (401, Status.BLOCKED),
        (403, Status.BLOCKED),
        (404, Status.NOT_FOUND),
        (410, Status.NOT_FOUND),
        (429, Status.RATE_LIMITED),
        (500, Status.UNREACHABLE),
        (301, Status.UNREACHABLE),
    ],
)
async def test_status_codes(code: int, status: Status) -> None:
    calls: list[int] = []

    def handler(_r: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(code)

    async with client(handler) as c:
        page = await fetch(c, "https://a.test/", no_sleep)
    assert page.status is status
    assert len(calls) == (3 if code in (429, 500) else 1), "only 429 and 5xx are retried"


@pytest.mark.parametrize("code", [403, 503, 200])
async def test_a_bot_challenge_is_a_refusal_whatever_its_status(code: int) -> None:
    calls: list[str] = []

    def handler(r: httpx.Request) -> httpx.Response:
        calls.append(r.url.path)
        return httpx.Response(code, headers={"cf-mitigated": "challenge"}, html="Just a moment...")

    async with client(handler) as c:
        page = await fetch(c, "https://a.test/", no_sleep)
        rules = await robots_for(c, "https://a.test", no_sleep)
    assert page.status is Status.BLOCKED and "challenge" in page.reason
    assert rules is None, "a challenged robots.txt reads nothing on the site"
    assert calls == ["/", "/robots.txt"], "a challenge is never retried"


async def test_robots_rules_for_every_bot_or_our_name_count_with_wildcards() -> None:
    text = "User-agent: Googlebot\nAllow: /\n\nUser-agent: *\nDisallow: /*.pdf$\nDisallow: /private\n"
    async with client(lambda _r: httpx.Response(200, text=text)) as c:
        rules = await robots_for(c, "https://a.test", no_sleep)
    assert rules is not None
    assert rules.allows("https://a.test/contact")
    assert not rules.allows("https://a.test/docs/a.pdf")
    assert not rules.allows("https://a.test/private/x"), "Googlebot's allowance is not ours"
    named = "User-agent: AIReadinessAudit\nDisallow: /\n\nUser-agent: *\nAllow: /\n"
    async with client(lambda _r: httpx.Response(200, text=named)) as c:
        rules = await robots_for(c, "https://a.test", no_sleep)
    assert rules is not None and not rules.allows("https://a.test/")


async def test_robots_txt_answers_follow_rfc_9309() -> None:
    async with client(lambda _r: httpx.Response(404)) as c:
        rules = await robots_for(c, "https://a.test", no_sleep)
    assert rules is not None and rules.allows("https://a.test/anything"), "no robots.txt means no rules"
    async with client(lambda _r: httpx.Response(503)) as c:
        assert await robots_for(c, "https://a.test", no_sleep) is None, "a down site is not read"


async def test_retries_then_succeeds_and_unreachable_sites_say_so() -> None:
    answers = iter([httpx.Response(503, headers={"retry-after": "1"}), httpx.Response(200, html="<p>ok</p>")])
    waits: list[float] = []

    async def record(seconds: float) -> None:
        waits.append(seconds)

    async with client(lambda _r: next(answers)) as c:
        page = await fetch(c, "https://a.test/", record)
    assert page.status is Status.OK and waits == [1.0]

    def refuse(_r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route")

    async with client(refuse) as c:
        page = await fetch(c, "https://a.test/", no_sleep)
    assert page.status is Status.UNREACHABLE and "check the address" in page.reason

    def slow(_r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    async with client(slow) as c:
        page = await fetch(c, "https://a.test/", no_sleep)
    assert page.reason == "network error: ReadTimeout"


async def test_non_html_and_odd_encodings() -> None:
    async with client(
        lambda _r: httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"})
    ) as c:
        assert (await fetch(c, "https://a.test/x", no_sleep)).status is Status.NOT_HTML
    odd = httpx.Response(200, content=b"<p>hi</p>", headers={"content-type": "text/html; charset=no-such"})
    async with client(lambda _r: odd) as c:
        page = await fetch(c, "https://a.test/", no_sleep)
    assert page.status is Status.OK and page.text == "<p>hi</p>"
