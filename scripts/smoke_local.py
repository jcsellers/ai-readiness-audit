"""Run the real Apify entry point against local storage with canned websites.

Exercises the SDK wiring (input, charged and uncharged push_data, SUMMARY
record, status message) without network. Usage: uv run python scripts/smoke_local.py
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any

from protego import Protego

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_readiness_audit import main as entry_point
from ai_readiness_audit.http import HTML_TYPES, Page, Robots
from ai_readiness_audit.models import Status
from tests.helpers import ROBOTS, acme

STORAGE = Path("storage")
PAGES = acme()


async def fake_robots(_client: Any, origin: str, _sleep: Any) -> Robots | None:
    if "private" in origin:
        text = "User-agent: *\nDisallow: /\n"
        return Robots(Protego.parse(text), text, True)
    return Robots(Protego.parse(ROBOTS), ROBOTS, True)


async def fake_fetch(_client: Any, url: str, _sleep: Any, _kinds: tuple[str, ...] = HTML_TYPES) -> Page:
    if "blocked" in url:
        return Page(Status.BLOCKED, "HTTP 403: the site refused automated access", 403)
    return PAGES.get(url, Page(Status.NOT_FOUND, "HTTP 404: no such page", 404))


def dataset() -> list[dict[str, Any]]:
    folder = STORAGE / "datasets" / "default"
    return [json.loads(p.read_text()) for p in sorted(folder.glob("*")) if not p.name.startswith("__")]


async def smoke() -> None:
    shutil.rmtree(STORAGE, ignore_errors=True)
    os.environ["APIFY_LOCAL_STORAGE_DIR"] = str(STORAGE)
    os.environ.setdefault("CRAWLEE_PURGE_ON_START", "0")
    path = STORAGE / "key_value_stores" / "default" / "INPUT.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"websites": ["acme.test", "blocked.test", "private.test", "www.acme.test"]}))
    entry_point.fetch = fake_fetch  # type: ignore[assignment]
    entry_point.robots_for = fake_robots  # type: ignore[assignment]
    entry_point.SAME_HOST_DELAY_SECONDS = 0.0  # type: ignore[assignment]
    try:
        await entry_point.main()
    except SystemExit:
        pass  # the SDK exits the process when a run ends
    summary = json.loads((STORAGE / "key_value_stores" / "default" / "SUMMARY").read_text())
    rows = dataset()
    print(json.dumps({"rows": rows, "summary": summary}, indent=2))
    assert [(r["website"], r["status"]) for r in rows] == [
        ("https://acme.test", "ok"),
        ("https://blocked.test", "blocked"),
        ("https://private.test", "disallowed_by_robots"),
    ], rows
    assert rows[0]["score"] == 100 and rows[2]["ai_search_access"] == "blocked"
    assert summary["charged_websites"] == 1
    assert summary["status"] == (
        "1 of 3 websites audited (average score 100; 0 block AI search crawlers); "
        "2 could not be read (not charged; see the SUMMARY); 1 duplicate(s) skipped"
    ), summary["status"]


if __name__ == "__main__":
    asyncio.run(smoke())
