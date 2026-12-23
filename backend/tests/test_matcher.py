import pytest

from app.config import settings
from app.demo_data import DEMO_DATASET_ID, ensure_demo_dataset
from app.services.dataset_store import load_profile
from app.services.ingestion import ingest_csv
from app.services.matcher import match_question

AMBIGUOUS_CSV = (
    "order_id,order_date,ship_date,unit_price,list_price,region,warehouse,customer_name\n"
    "1,2024-01-05,2024-01-07,10.0,12.0,North,East,Ann\n"
    "2,2024-01-06,2024-01-09,20.0,22.0,West,West,Bob\n"
    "3,2024-02-01,2024-02-03,30.0,33.0,West,North,Cy\n"
)


@pytest.fixture(scope="module")
def demo_profile(tmp_path_factory):
    # Module-scoped, so the demo dataset is built once for all tests in this file.
    patcher = pytest.MonkeyPatch()
    patcher.setattr(settings, "data_dir", tmp_path_factory.mktemp("demo") / "data")
    try:
        ensure_demo_dataset()
        return load_profile(DEMO_DATASET_ID)
    finally:
        patcher.undo()


@pytest.fixture()
def ambiguous_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    csv_path = tmp_path / "amb.csv"
    csv_path.write_text(AMBIGUOUS_CSV, encoding="utf-8", newline="\n")
    return ingest_csv(csv_path, "amb", "Amb", "sales_data")


def pairs(matches):
    return {(m.term, m.column) for m in matches.columns}


def test_abbreviation_maps_to_column(demo_profile):
    m = match_question("What is the rev by category?", demo_profile)
    assert ("rev", "total_revenue") in pairs(m)
    assert ("category", "category") in pairs(m)
    assert m.ambiguities == []


def test_typo_maps_to_column(demo_profile):
    m = match_question("revnue by region", demo_profile)
    assert ("revnue", "total_revenue") in pairs(m)
    assert ("region", "region") in pairs(m)


def test_plain_question_has_no_ambiguity(demo_profile):
    m = match_question("Which category had the biggest revenue drop last month?", demo_profile)
    assert m.ambiguities == []
    assert {"total_revenue", "category"} <= {c.column for c in m.columns}


def test_date_is_ambiguous_with_two_date_columns(demo_profile):
    m = match_question("Show revenue by date", demo_profile)
    assert len(m.ambiguities) == 1
    amb = m.ambiguities[0]
    assert (amb.kind, amb.term) == ("column", "date")
    assert amb.options == ["order_date", "ship_date"]
    assert "order_date or ship_date" in amb.question


def test_specific_date_phrase_is_not_ambiguous(demo_profile):
    for phrase, column in (("order date", "order_date"), ("ship date", "ship_date")):
        m = match_question(f"Revenue by {phrase}", demo_profile)
        assert m.ambiguities == []
        assert (phrase, column) in pairs(m)


def test_full_column_name_is_never_ambiguous(demo_profile):
    m = match_question("Revenue by order_date", demo_profile)
    assert m.ambiguities == []
    assert ("order_date", "order_date") in pairs(m)


def test_value_typo_maps_to_value(demo_profile):
    m = match_question("revenue for electrnics", demo_profile)
    assert [(v.term, v.column, v.value) for v in m.values] == [
        ("electrnics", "category", "Electronics")
    ]


def test_multi_word_value_with_and(demo_profile):
    m = match_question("sales of home and kitchen", demo_profile)
    assert [(v.column, v.value) for v in m.values] == [("category", "Home & Kitchen")]


def test_exact_values_in_different_columns(demo_profile):
    m = match_question("revenue for electronics in the west region", demo_profile)
    assert {(v.column, v.value) for v in m.values} >= {
        ("category", "Electronics"),
        ("region", "West"),
    }


def test_same_kind_numeric_columns_are_ambiguous(ambiguous_profile):
    m = match_question("average price", ambiguous_profile)
    assert [(a.term, a.options) for a in m.ambiguities] == [
        ("price", ["unit_price", "list_price"])
    ]


def test_value_in_two_columns_is_ambiguous(ambiguous_profile):
    m = match_question("sales in the west", ambiguous_profile)
    assert len(m.ambiguities) == 1
    amb = m.ambiguities[0]
    assert (amb.kind, amb.term) == ("value", "west")
    assert amb.options == ["region West", "warehouse West"]


def test_naming_the_column_resolves_value_ambiguity(ambiguous_profile):
    m = match_question("sales in the west region", ambiguous_profile)
    assert m.ambiguities == []
    assert [(v.column, v.value) for v in m.values] == [("region", "West")]


def test_different_kind_columns_are_not_ambiguous(ambiguous_profile):
    m = match_question("how many orders", ambiguous_profile)
    assert m.ambiguities == []
    assert {c.column for c in m.columns} == {"order_id", "order_date"}  # both become hints