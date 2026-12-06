"""The dataset schema, input schema and README describe what the code delivers."""

from __future__ import annotations

import json
from dataclasses import fields
from pathlib import Path

from ai_readiness_audit import crawlers
from ai_readiness_audit.models import SiteRow, Status
from ai_readiness_audit.score import WEIGHTS

ROOT = Path(__file__).resolve().parents[1]
DATASET = json.loads((ROOT / ".actor" / "dataset_schema.json").read_text())
INPUT = json.loads((ROOT / ".actor" / "input_schema.json").read_text())
README = (ROOT / "README.md").read_text()


def test_every_row_field_is_declared_in_order() -> None:
    assert list(DATASET["fields"]["properties"]) == [f.name for f in fields(SiteRow)]


def test_every_status_is_declared() -> None:
    assert DATASET["fields"]["properties"]["status"]["enum"] == [s.value for s in Status]


def test_the_overview_shows_only_real_fields() -> None:
    shown = DATASET["views"]["overview"]["transformation"]["fields"]
    assert set(shown) <= {f.name for f in fields(SiteRow)}


def test_input_defaults_match_the_code() -> None:
    props = INPUT["properties"]
    assert props["checkLlmsTxt"]["default"] is True and props["checkSitemap"]["default"] is True


def test_the_readme_lists_every_crawler_and_weight() -> None:
    for agent in crawlers.SEARCH + crawlers.TRAINING:
        assert f"`{agent}`" in README, agent
    for points in WEIGHTS.values():
        assert f"| {points} |" in README
