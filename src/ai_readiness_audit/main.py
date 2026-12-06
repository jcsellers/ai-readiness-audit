"""Apify entry point: wires ``run.run`` to the SDK. Keep logic out of this file."""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Any, cast
from urllib.parse import urlsplit

import httpx
from apify import Actor

from ai_readiness_audit.deadline import platform_time_left
from ai_readiness_audit.http import HTML_TYPES, Page, Robots, fetch, make_client, real_sleep, robots_for
from ai_readiness_audit.run import InputError, parse_input, run

SAME_HOST_DELAY_SECONDS = 1.0


class DatasetSink:
    async def push(self, rows: list[dict[str, Any]], event: str | None) -> tuple[int, bool]:
        if event is None:  # unbilled rows: failures the buyer should still see
            await cast(Any, Actor).push_data(rows)
            return len(rows), False
        result: Any = await cast(Any, Actor).push_data(rows, charged_event_name=event)
        if bool(result.event_charge_limit_reached):
            return int(result.charged_count), True
        return len(rows), False


class PoliteReader:
    """One client for the run; robots.txt read once per site; a pause between requests to one site."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client
        self._robots: dict[str, Robots | None] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._last: dict[str, float] = {}

    async def _pace(self, host: str) -> None:
        wait = self._last.get(host, 0.0) + SAME_HOST_DELAY_SECONDS - time.monotonic()
        if wait > 0:
            await asyncio.sleep(wait)
        self._last[host] = time.monotonic()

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
    async with Actor:
        try:
            params = parse_input(await Actor.get_input())
        except InputError as exc:
            await Actor.fail(status_message=str(exc))
            return
        Actor.log.info("Auditing %d website(s)", len(params.websites))
        async with make_client() as client:
            summary = await run(
                params,
                PoliteReader(client),
                DatasetSink(),
                lambda: datetime.now(UTC).isoformat(timespec="seconds"),
                lambda: datetime.now(UTC).date(),
                time_left=platform_time_left(),
            )
        await Actor.set_value("SUMMARY", summary.to_dict())
        await Actor.set_status_message(summary.status_line(), is_terminal=True)
