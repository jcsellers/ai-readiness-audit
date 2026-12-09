"""Apify entry point: wires ``run.run`` to the SDK. Keep logic out of this file."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx
from apify import Actor
from storewatch.apify_sink import apify_sink
from storewatch.batching import RowsSink
from storewatch.deadline import platform_time_left
from storewatch.pacing import HostPacer
from storewatch.startup import bounded, started

from ai_readiness_audit.http import HTML_TYPES, Page, Robots, fetch, make_client, real_sleep, robots_for
from ai_readiness_audit.run import InputError, parse_input, run

SAME_HOST_DELAY_SECONDS = 1.0


class PoliteReader:
    """One client for the run; robots.txt read once per site; a pause between requests to one site."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client
        self._robots: dict[str, Robots | None] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._pacer = HostPacer(SAME_HOST_DELAY_SECONDS)  # one request start a second per site

    async def _pace(self, host: str) -> None:
        await self._pacer.wait(host)

    async def robots(self, origin: str) -> Robots | None:
        host = urlsplit(origin).netloc
        async with self._locks.setdefault(host, asyncio.Lock()):
            if host not in self._robots:
                await self._pace(host)
                self._robots[host] = await robots_for(self._client, origin, real_sleep)
        return self._robots[host]

    async def fetch(self, url: str, kinds: tuple[str, ...] = HTML_TYPES) -> Page:
        host = urlsplit(url).netloc
        async with self._locks.setdefault(host, asyncio.Lock()):
            await self._pace(host)
            page = await fetch(self._client, url, real_sleep, kinds)
        Actor.log.info("%s: %s %s", url, page.status.value, page.reason)
        return page


async def main() -> None:
    async with started(Actor):
        try:
            params = parse_input(await bounded(Actor.get_input, "Reading the input"))
        except InputError as exc:
            await Actor.fail(status_message=str(exc))
            return
        Actor.log.info("Auditing %d website(s)", len(params.websites))
        async with make_client() as client:
            sink = apify_sink()  # rows go out in batches; the spending limit is counted exactly
            try:
                summary = await run(
                    params,
                    PoliteReader(client),
                    RowsSink(sink),
                    lambda: datetime.now(UTC).isoformat(timespec="seconds"),
                    lambda: datetime.now(UTC).date(),
                    time_left=platform_time_left(),
                )
            finally:
                await sink.flush()
        await Actor.set_value("SUMMARY", summary.to_dict())
        await Actor.set_status_message(summary.status_line(), is_terminal=True)
