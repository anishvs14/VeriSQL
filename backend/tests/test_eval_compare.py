from app.services.eval_runner import QuestionResult, compute_metrics, results_match
from app.services.sql_executor import QueryResult


def qr(columns, rows) -> QueryResult:
    return QueryResult(
        columns=columns,
        rows=rows,
        row_count=len(rows),
        possibly_truncated=False,
        executed_sql="",
        elapsed_ms=0,
    )


def test_same_rows_in_any_order_match_when_unordered():
    gold = qr(["c", "n"], [["a", 1], ["b", 2]])
    actual = qr(["x", "y"], [["b", 2], ["a", 1]])
    assert results_match(gold, actual) is True


def test_order_matters_only_when_ordered():
    gold = qr(["c"], [["a"], ["b"]])
    actual = qr(["c"], [["b"], ["a"]])
    assert results_match(gold, actual, ordered=True) is False
    assert results_match(gold, actual, ordered=False) is True


def test_numbers_are_compared_with_tolerance_and_ignore_int_vs_float():
    gold = qr(["n"], [[3], [10.0]])
    actual = qr(["n"], [[3.0], [10.004]])
    assert results_match(gold, actual) is True
    assert results_match(qr(["n"], [[10.0]]), qr(["n"], [[10.02]])) is False


def test_column_names_and_order_are_ignored():
    gold = qr(["category", "revenue"], [["Books", 5.5]])
    actual = qr(["total", "name"], [[5.5, "Books"]])
    assert results_match(gold, actual) is True


def test_extra_columns_are_allowed_but_missing_ones_are_not():
    gold = qr(["category"], [["Electronics"]])
    assert results_match(gold, qr(["category", "drop"], [["Electronics", -44769.57]])) is True
    assert results_match(qr(["a", "b"], [["x", 1]]), qr(["a"], [["x"]])) is False


def test_wrong_values_or_row_counts_do_not_match():
    gold = qr(["category"], [["Electronics"]])
    assert results_match(gold, qr(["category"], [["Sports"]])) is False
    assert results_match(gold, qr(["category"], [["Electronics"], ["Sports"]])) is False


def test_nulls_and_whitespace():
    assert results_match(qr(["a"], [[None]]), qr(["a"], [[None]])) is True
    assert results_match(qr(["a"], [[None]]), qr(["a"], [["x"]])) is False
    assert results_match(qr(["a"], [["West"]]), qr(["a"], [[" West "]])) is True


def make_result(qid, expected="success", correct=True, first=True, attempts=1, failure=None, tags=()):
    return QuestionResult(
        id=qid,
        question=qid,
        tags=list(tags),
        expected_status=expected,
        outcome="correct" if correct else "wrong_result",
        correct=correct,
        first_pass_correct=first,
        attempts=attempts,
        attempt_statuses=["success"] * attempts,
        failure_type=failure,
        signature="s",
    )


def test_compute_metrics():
    results = [
        make_result("a", tags=["time"]),
        make_result("b", first=False, attempts=2, tags=["time"]),  # recovered by retry
        make_result("c", correct=False, first=False, attempts=4, failure="gave_up_execution_error", tags=["hard"]),
        make_result("d", correct=False, first=False, attempts=1, failure="wrong_result", tags=["hard"]),
        make_result("e1", expected="needs_clarification", attempts=0),
        make_result("e2", expected="needs_clarification", correct=False, first=False, attempts=1,
                    failure="clarification_missing"),
    ]
    m = compute_metrics(results)
    assert (m.total_questions, m.answerable_questions) == (6, 4)
    assert m.first_pass_accuracy == 0.25  # only "a"
    assert m.post_retry_accuracy == 0.5  # "a" and "b"
    assert m.recovered_by_retry == 1
    assert m.avg_attempts == 2.0  # (1 + 2 + 4 + 1) / 4
    assert (m.clarification_questions, m.clarification_accuracy) == (2, 0.5)
    assert m.failure_types == {
        "gave_up_execution_error": 1,
        "wrong_result": 1,
        "clarification_missing": 1,
    }
    assert m.accuracy_by_tag == {"hard": 0.0, "time": 1.0}