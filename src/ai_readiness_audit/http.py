"""The only code that sends requests. The access policy is the product's legal
boundary, so it lives here and nowhere else:

* Only pages a site's ``robots.txt`` lets any bot read (RFC 9309, wildcards
  included): the rules for ``User-agent: *`` or our own name count, and a
  search engine's allowance is not ours.
* One plain GET per page, under an honest User-Agent that names us. No login,
  no proxies, no CAPTCHA solving, no headless browser, no rotating identities,
  and no cookies: the client refuses every cookie a site sets.
* A 401 or 403, or a bot challenge (``cf-mitigated: challenge``) whatever its
  status, is a refusal: we stop and report ``blocked``, and never retry it with
  a different identity.
* A 429 or 5xx is retried a small, fixed number of times with a capped wait.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx
from protego import Protego

from ai_readiness_audit.models import Status

ROBOT_NAME = "AIReadinessAudit"
USER_AGENT = f"{ROBOT_NAME}/0.1 (+https://apify.com; reads robots.txt, llms.txt, sitemaps and allowed pages)"
MAX_RETRIES = 2
MAX_RETRY_AFTER_SECONDS = 30.0
MAX_BYTES = 10_000_000  # news home pages put megabytes of inline script before the body
HTML_TYPES = ("text/html", "application/xhtml")
TEXT_TYPES = ("text/plain", "text/markdown", "text/x-markdown")
XML_TYPES = ("application/xml", "text/xml", "application/x-gzip", "application/gzip")

Sleep = Callable[[float], Awaitable[None]]


async def real_sleep(seconds: float) -> None:
    await asyncio.sleep(seconds)


def _no_cookies() -> CookieJar:
    # Passed as a jar, httpx keeps it (a Cookies object would be copied into a default jar).
    return CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))


def make_client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    # trust_env=False: an environment proxy would change who we appear to be.
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"},
        timeout=httpx.Timeout(20.0),
        follow_redirects=True,
        trust_env=False,
        cookies=_no_cookies(),
        transport=transport,
    )


@dataclass
class Page:
    status: Status
    reason: str = ""
    http_status: int | None = None
    text: str = ""
    final_url: str = ""
    headers: dict[str, str] | None = None


def is_challenge(response: httpx.Response) -> bool:
    """A bot challenge page (Cloudflare marks it ``cf-mitigated: challenge``). It is a refusal."""
    return response.headers.get("cf-mitigated", "").strip().lower() == "challenge"


def _wait(response: httpx.Response, attempt: int) -> float:
    try:
        wait = float(response.headers.get("retry-after", ""))
    except ValueError:
        wait = 2.0 * (attempt + 1)
    return max(0.0, min(wait, MAX_RETRY_AFTER_SECONDS))


async def _get(client: httpx.AsyncClient, url: str, sleep: Sleep) -> tuple[httpx.Response | None, bytes, str]:
    """(response, body, reason). The body is cut off at MAX_BYTES + 1."""
    reason = ""
    for attempt in range(MAX_RETRIES + 1):
        last = attempt == MAX_RETRIES
        try:
            async with client.stream("GET", url) as response:
                code = response.status_code
                if is_challenge(response):
                    return response, b"", ""  # a refusal: never retried, body not read
                if (code == 429 or code >= 500) and not last:
                    await sleep(_wait(response, attempt))
                    continue
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        break
                return response, bytes(body), ""
        except httpx.HTTPError as exc:
            reason = (
                "could not connect: check the address"
                if isinstance(exc, httpx.ConnectError)
                else f"network error: {type(exc).__name__}"
            )
            if not last:
                await sleep(2.0 * (attempt + 1))
    return None, b"", reason


class Robots:
    """One site's robots.txt: its rules for us, and its text for the audit.

    ``None`` rules means none were set (no file, or a 4xx): everything is allowed.
    """

    def __init__(self, rules: Protego | None, text: str = "", found: bool = False) -> None:
        self._rules = rules
        self.text = text
        self.found = found

    def allows(self, url: str, agent: str = ROBOT_NAME) -> bool:
        return self._rules is None or self._rules.can_fetch(url, agent)

    def sitemaps(self) -> list[str]:
        return [] if self._rules is None else list(self._rules.sitemaps)


async def robots_for(client: httpx.AsyncClient, origin: str, sleep: Sleep) -> Robots | None:
    """The rules ``origin``'s robots.txt sets for us; None if it cannot be read.

    RFC 9309: a 4xx robots.txt means no rules; a 5xx, a challenge or no answer
    means nothing on the site should be read for now.
    """
    response, body, _ = await _get(client, f"{origin}/robots.txt", sleep)
    if response is None or response.status_code >= 500 or is_challenge(response):
        return None
    if response.status_code >= 400:
        return Robots(None)
    text = body.decode("utf-8", errors="replace")
    return Robots(Protego.parse(text), text, found=True)


async def fetch(
    client: httpx.AsyncClient, url: str, sleep: Sleep, kinds: tuple[str, ...] = HTML_TYPES
) -> Page:
    """One page under the access policy; ``kinds`` are the content types accepted (HTML by default)."""
    response, body, reason = await _get(client, url, sleep)
    if response is None:
        return Page(Status.UNREACHABLE, reason)
    code = response.status_code
    final = str(response.url)
    if is_challenge(response):
        return Page(
            Status.BLOCKED, f"HTTP {code}: the site answered with a bot challenge", code, final_url=final
        )
    if code in (401, 403):
        return Page(Status.BLOCKED, f"HTTP {code}: the site refused automated access", code, final_url=final)
    if code in (404, 410):
        return Page(Status.NOT_FOUND, f"HTTP {code}: no such page", code, final_url=final)
    if code == 429:
        return Page(Status.RATE_LIMITED, "HTTP 429: rate limited by the site", code, final_url=final)
    if code >= 500:
        return Page(Status.UNREACHABLE, f"HTTP {code}: the site had a server error", code, final_url=final)
    if code != 200:
        return Page(Status.UNREACHABLE, f"HTTP {code}: unexpected response", code, final_url=final)
    content_type = response.headers.get("content-type", "").lower()
    if content_type and not content_type.startswith(kinds):
        return Page(Status.NOT_HTML, f"not a web page ({content_type.split(';')[0]})", code, final_url=final)
    encoding = response.encoding or "utf-8"
    try:
        text = body[:MAX_BYTES].decode(encoding, errors="replace")
    except LookupError:
        text = body[:MAX_BYTES].decode("utf-8", errors="replace")
    headers = {k.lower(): v for k, v in response.headers.items() if k.lower() != "set-cookie"}
    return Page(Status.OK, "", code, text, final, headers)
