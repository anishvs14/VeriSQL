from datetime import date

import pytest

from app.config import settings
from app.demo_data import DEMO_DATASET_ID, ensure_demo_dataset
from app.services.context_builder import build_schema_context, describe_months, estimate_tokens
from app.services.dataset_store import load_profile
from app.services.matcher import ColumnMatch, MatchResult, ValueMatch


@pytest.fixture(scope="module")
def demo_profile(tmp_path_factory):
    patcher = pytest.MonkeyPatch()
    patcher.setattr(settings, "data_dir", tmp_path_factory.mktemp("demo") / "data")
    try:
        ensure_demo_dataset()
        return load_profile(DEMO_DATASET_ID)
    finally:
        patcher.undo()


def test_full_detail_and_month_ranges_when_budget_allows(tiny_dataset):
    ctx = build_schema_context(load_profile(tiny_dataset))
    assert "values: Books, Games, Toys" in ctx
    assert "Sample rows (JSON):" in ctx
    assert "Latest month: 2024-02 (2024-02-01 to 2024-02-29)" in ctx
    assert "month before: 2024-01 (2024-01-01 to 2024-01-31)" in ctx


def test_small_budget_reduces_detail_but_keeps_every_column(demo_profile):
    large = build_schema_context(demo_profile)
    small = build_schema_context(demo_profile, max_tokens=350)
    assert estimate_tokens(small) <= 350
    assert len(small) < len(large)
    for col in demo_profile.columns:
        assert f"- {col.name} (" in small


def test_impossible_budget_still_keeps_every_column(demo_profile):
    ctx = build_schema_context(demo_profile, max_tokens=10)
    for col in demo_profile.columns:
        assert f"- {col.name} (" in ctx


def test_month_before_rolls_back_the_year():
    text = describe_months(date(2024, 1, 15))
    assert "Latest month: 2024-01 (2024-01-01 to 2024-01-31)" in text
    assert "month before: 2023-12 (2023-12-01 to 2023-12-31)" in text


def test_hints_are_included_and_neutralized(tiny_dataset):
    matches = MatchResult(
        columns=[ColumnMatch("rev", "revenue", 92.0)],
        values=[ValueMatch("x", "category", "<b>Evil</b>", 100.0)],
    )
    ctx = build_schema_context(load_profile(tiny_dataset), matches)
    assert '"rev" -> column revenue' in ctx
    assert "\u2039b\u203aEvil" in ctx
    assert "<b>" not in ctx