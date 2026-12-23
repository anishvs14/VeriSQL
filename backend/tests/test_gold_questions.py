import pytest

from app.config import settings
from app.demo_data import DEMO_DATASET_ID, ensure_demo_dataset
from app.services.dataset_store import load_profile
from app.services.eval_runner import load_gold_questions
from app.services.matcher import match_question
from app.services.sql_executor import run_safe_query

QUESTIONS = load_gold_questions()
ANSWERABLE = [q for q in QUESTIONS if q.expected_status == "success"]
CLARIFICATION = [q for q in QUESTIONS if q.expected_status == "needs_clarification"]


@pytest.fixture(scope="module")
def demo_profile(tmp_path_factory):
    # The data_dir patch must stay active while the tests run (they execute SQL), so yield.
    patcher = pytest.MonkeyPatch()
    patcher.setattr(settings, "data_dir", tmp_path_factory.mktemp("demo") / "data")
    ensure_demo_dataset()
    yield load_profile(DEMO_DATASET_ID)
    patcher.undo()


def test_gold_file_is_well_formed():
    assert 20 <= len(QUESTIONS) <= 30
    assert len({q.id for q in QUESTIONS}) == len(QUESTIONS)
    assert len(CLARIFICATION) >= 2


def test_ordered_questions_have_an_order_by():
    for q in ANSWERABLE:
        if q.ordered:
            assert "ORDER BY" in q.gold_sql.upper(), q.id


@pytest.mark.parametrize("q", ANSWERABLE, ids=lambda q: q.id)
def test_gold_sql_runs_and_returns_untruncated_rows(q, demo_profile):
    result = run_safe_query(DEMO_DATASET_ID, q.gold_sql)
    assert result.row_count >= 1
    assert result.possibly_truncated is False


@pytest.mark.parametrize("q", ANSWERABLE, ids=lambda q: q.id)
def test_answerable_questions_do_not_trigger_clarification(q, demo_profile):
    assert match_question(q.question, demo_profile).ambiguities == []


@pytest.mark.parametrize("q", CLARIFICATION, ids=lambda q: q.id)
def test_clarification_questions_do_trigger_clarification(q, demo_profile):
    assert match_question(q.question, demo_profile).ambiguities != []


def test_headline_question_gold_is_electronics(demo_profile):
    q = next(q for q in QUESTIONS if q.question.startswith("Which category had the biggest revenue drop"))
    assert run_safe_query(DEMO_DATASET_ID, q.gold_sql).rows == [["Electronics"]]