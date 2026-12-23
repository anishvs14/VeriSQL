import pytest

from app.config import settings
from app.services.eval_runner import (
    EvalAborted,
    GoldQuestion,
    cache_path,
    load_report,
    run_eval,
)
from app.services.ingestion import ingest_csv
from app.services.llm_client import LLMError, LLMRateLimitError

GOOD_TOP = "SELECT category, SUM(revenue) AS total FROM orders GROUP BY category ORDER BY total DESC LIMIT 1"
GOOD_COUNT = "SELECT COUNT(*) AS order_count FROM orders"
BAD_SQL = "SELECT nope FROM orders"

TOP_Q = GoldQuestion(
    id="t1",
    question="Which category earns the most?",
    gold_sql="SELECT category FROM orders GROUP BY category ORDER BY SUM(revenue) DESC LIMIT 1",
    ordered=True,
    tags=["top_n"],
)
COUNT_Q = GoldQuestion(
    id="t2",
    question="How many orders?",
    gold_sql="SELECT COUNT(*) AS n FROM orders",
    tags=["aggregate"],
)


def no_sleep(_seconds):
    pass


def run(tiny_dataset, llm, questions, **kwargs):
    kwargs.setdefault("delay_seconds", 0)
    kwargs.setdefault("sleep", no_sleep)
    return run_eval(tiny_dataset, llm, questions=questions, **kwargs)


def test_all_correct_on_first_attempt(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply(GOOD_TOP), "Games.", gen_reply(GOOD_COUNT), "5 orders."])
    report = run(tiny_dataset, llm, [TOP_Q, COUNT_Q])

    assert [r.outcome for r in report.results] == ["correct", "correct"]
    m = report.metrics
    assert (m.first_pass_accuracy, m.post_retry_accuracy) == (1.0, 1.0)
    assert m.avg_attempts == 1.0 and m.recovered_by_retry == 0
    assert report.model == "scripted"  # providers without a .model fall back to their name


def test_retry_recovery_shows_in_first_pass_vs_post_retry(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply(BAD_SQL), gen_reply(GOOD_TOP), "Games."])
    report = run(tiny_dataset, llm, [TOP_Q])

    result = report.results[0]
    assert result.correct is True and result.first_pass_correct is False
    assert result.attempts == 2
    assert result.attempt_statuses == ["execution_error", "success"]
    assert report.metrics.first_pass_accuracy == 0.0
    assert report.metrics.post_retry_accuracy == 1.0
    assert report.metrics.recovered_by_retry == 1


def test_wrong_result_and_gave_up_are_classified(tiny_dataset, make_llm, gen_reply):
    wrong = "SELECT COUNT(*) AS n FROM orders WHERE revenue > 10"  # 4 instead of 5
    llm = make_llm([gen_reply(wrong), "4 orders.", *[gen_reply(BAD_SQL)] * 4])
    report = run(tiny_dataset, llm, [COUNT_Q, TOP_Q])

    assert [r.outcome for r in report.results] == ["wrong_result", "gave_up"]
    assert report.metrics.failure_types == {
        "wrong_result": 1,
        "gave_up_execution_error": 1,
    }
    assert report.metrics.post_retry_accuracy == 0.0


def test_clarification_cases(tmp_path, monkeypatch, make_llm, gen_reply):
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    csv_path = tmp_path / "dates.csv"
    csv_path.write_text(
        "order_date,ship_date,revenue\n2024-01-05,2024-01-07,10.0\n", encoding="utf-8", newline="\n"
    )
    ingest_csv(csv_path, dataset_id="dates", display_name="Dates", table_name="orders")

    expects_clarification = GoldQuestion(
        id="c1", question="revenue by date", expected_status="needs_clarification"
    )
    clarification_missing = GoldQuestion(
        id="c2", question="total revenue", expected_status="needs_clarification"
    )
    unexpected = GoldQuestion(
        id="c3", question="revenue by date again", gold_sql="SELECT SUM(revenue) FROM orders"
    )
    llm = make_llm([gen_reply("SELECT SUM(revenue) AS r FROM orders"), "10."])  # only for c2
    report = run_eval(
        "dates", llm, questions=[expects_clarification, clarification_missing, unexpected],
        delay_seconds=0, sleep=no_sleep,
    )

    assert [r.outcome for r in report.results] == [
        "clarification_ok",
        "clarification_missing",
        "unexpected_clarification",
    ]
    assert report.metrics.clarification_accuracy == 0.5
    assert report.metrics.failure_types == {
        "clarification_missing": 1,
        "unexpected_clarification": 1,
    }


def test_failed_run_resumes_from_the_cache(tiny_dataset, make_llm, gen_reply):
    first = make_llm([gen_reply(GOOD_TOP), "Games.", LLMError("provider is down")])
    with pytest.raises(EvalAborted, match="provider is down"):
        run(tiny_dataset, first, [TOP_Q, COUNT_Q])
    assert cache_path().exists()  # t1 was saved before the failure

    second = make_llm([gen_reply(GOOD_COUNT), "5 orders."])  # only t2 is re-run
    report = run(tiny_dataset, second, [TOP_Q, COUNT_Q])
    assert len(second.calls) == 2
    assert [r.id for r in report.results] == ["t1", "t2"]
    assert all(r.correct for r in report.results)


def test_changed_gold_sql_invalidates_the_cache(tiny_dataset, make_llm, gen_reply):
    run(tiny_dataset, make_llm([gen_reply(GOOD_COUNT), "5 orders."]), [COUNT_Q])

    changed = COUNT_Q.model_copy(update={"gold_sql": "SELECT COUNT(*) AS n FROM orders WHERE revenue > 0"})
    llm = make_llm([gen_reply(GOOD_COUNT), "5 orders."])
    run(tiny_dataset, llm, [changed])
    assert len(llm.calls) == 2  # not served from the cache

    unchanged_llm = make_llm([])  # would raise if called
    run(tiny_dataset, unchanged_llm, [changed])
    assert unchanged_llm.calls == []


def test_use_cache_false_ignores_existing_results(tiny_dataset, make_llm, gen_reply):
    run(tiny_dataset, make_llm([gen_reply(GOOD_COUNT), "5 orders."]), [COUNT_Q])
    llm = make_llm([gen_reply(GOOD_COUNT), "5 orders."])
    run(tiny_dataset, llm, [COUNT_Q], use_cache=False)
    assert len(llm.calls) == 2


def test_rate_limit_is_retried_with_exponential_backoff(tiny_dataset, make_llm, gen_reply):
    sleeps: list[float] = []
    llm = make_llm(
        [
            LLMRateLimitError("slow", retry_after=3.0),
            LLMRateLimitError("slow", retry_after=3.0),
            gen_reply(GOOD_COUNT),
            "5 orders.",
        ]
    )
    report = run(tiny_dataset, llm, [COUNT_Q], sleep=sleeps.append)

    assert report.results[0].correct is True
    assert sleeps == [3.0, 4.0]  # max(retry_after, 2 * 2**n): 3 vs 2, then 3 vs 4


def test_persistent_rate_limit_aborts_and_keeps_progress(tiny_dataset, make_llm, gen_reply):
    sleeps: list[float] = []
    llm = make_llm(
        [gen_reply(GOOD_COUNT), "5 orders."] + [LLMRateLimitError("slow", retry_after=1.0)] * 3
    )
    with pytest.raises(EvalAborted, match="Rate limit persisted"):
        run(tiny_dataset, llm, [COUNT_Q, TOP_Q], max_backoff_retries=2, sleep=sleeps.append)
    assert sleeps == [2.0, 4.0]
    assert cache_path().exists()  # the first question is saved


def test_pause_between_uncached_questions_only(tiny_dataset, make_llm, gen_reply):
    sleeps: list[float] = []
    llm = make_llm([gen_reply(GOOD_TOP), "Games.", gen_reply(GOOD_COUNT), "5 orders."])
    run(tiny_dataset, llm, [TOP_Q, COUNT_Q], delay_seconds=0.5, sleep=sleeps.append)
    assert sleeps == [0.5]  # between the two questions, not after the last


def test_report_is_saved_and_loadable(tiny_dataset, make_llm, gen_reply, tmp_path):
    out = tmp_path / "out" / "report.json"
    llm = make_llm([gen_reply(GOOD_COUNT), "5 orders."])
    report = run(tiny_dataset, llm, [COUNT_Q], results_file=out)

    loaded = load_report(out)
    assert loaded == report
    assert loaded.metrics.post_retry_accuracy == 1.0
    assert load_report(tmp_path / "missing.json") is None