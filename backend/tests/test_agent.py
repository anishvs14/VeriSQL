import pytest

from app.services.agent import run_agent
from app.services.llm_client import LLMError, LLMRateLimitError

QUESTION = "Which category earns the most?"
GOOD_SQL = "SELECT category, SUM(revenue) AS total FROM orders GROUP BY category ORDER BY total DESC"
BAD_SQL = "SELECT nope FROM orders"
SUMMARY = "Games had the highest revenue at 70.00."


def test_success_on_first_attempt(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply(GOOD_SQL), SUMMARY])
    resp = run_agent(tiny_dataset, QUESTION, llm)

    assert resp.status == "success"
    assert resp.answer == SUMMARY
    assert resp.chart_type == "bar"
    assert resp.sql.endswith("LIMIT 200")  # the validated SQL that actually ran
    assert resp.result.rows[0] == ["Games", 70.0]
    assert len(resp.attempts) == 1
    assert resp.attempts[0].status == "success"
    assert resp.attempts[0].sql == GOOD_SQL  # as the LLM wrote it
    assert resp.attempts[0].row_count == 3
    assert llm.calls[0]["json_mode"] is True  # SQL generation uses JSON mode
    assert llm.calls[1]["json_mode"] is False  # the answer is free text


def test_self_corrects_after_execution_error(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply("SELECT categ FROM orders"), gen_reply(GOOD_SQL), SUMMARY])
    resp = run_agent(tiny_dataset, QUESTION, llm)

    assert resp.status == "success"
    assert [a.status for a in resp.attempts] == ["execution_error", "success"]
    first_error_line = resp.attempts[0].error.splitlines()[0]
    retry_prompt = llm.calls[1]["messages"][1]["content"]
    assert "PREVIOUS FAILED ATTEMPTS" in retry_prompt
    assert "SELECT categ FROM orders" in retry_prompt  # the failing SQL goes back to the LLM
    assert first_error_line in retry_prompt  # ...with DuckDB's exact error
    assert "revenue (DOUBLE)" in retry_prompt  # ...and the schema again


def test_self_corrects_after_validation_error(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply("DROP TABLE orders"), gen_reply(GOOD_SQL), SUMMARY])
    resp = run_agent(tiny_dataset, QUESTION, llm)

    assert resp.status == "success"
    assert [a.status for a in resp.attempts] == ["validation_error", "success"]
    assert "Only SELECT" in resp.attempts[0].error


def test_gives_up_after_all_attempts_fail(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply(BAD_SQL)] * 4)  # 1 initial attempt + 3 retries
    resp = run_agent(tiny_dataset, QUESTION, llm)

    assert resp.status == "failed"
    assert [a.status for a in resp.attempts] == ["execution_error"] * 4
    assert resp.sql is None and resp.result is None
    assert "4 attempts" in resp.answer
    assert len(llm.calls) == 4  # no answer-synthesis call after a failure


def test_max_retries_is_configurable(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply(BAD_SQL)] * 2)
    resp = run_agent(tiny_dataset, QUESTION, llm, max_retries=1)

    assert resp.status == "failed"
    assert len(resp.attempts) == 2
    assert "2 attempts" in resp.answer


def test_invalid_json_counts_as_an_attempt(tiny_dataset, make_llm, gen_reply):
    llm = make_llm(["I think the answer is 42", gen_reply(GOOD_SQL), SUMMARY])
    resp = run_agent(tiny_dataset, QUESTION, llm)

    assert resp.status == "success"
    assert [a.status for a in resp.attempts] == ["llm_output_error", "success"]
    assert resp.attempts[0].sql is None
    assert "not valid JSON" in llm.calls[1]["messages"][1]["content"]


def test_markdown_fenced_json_is_accepted(tiny_dataset, make_llm, gen_reply):
    fenced = "```json\n" + gen_reply(GOOD_SQL) + "\n```"
    resp = run_agent(tiny_dataset, QUESTION, make_llm([fenced, SUMMARY]))

    assert resp.status == "success"
    assert len(resp.attempts) == 1


def test_chart_type_is_sanity_checked(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply("SELECT COUNT(*) AS n FROM orders", "bar"), "There are 5 orders."])
    resp = run_agent(tiny_dataset, "How many orders?", llm)

    assert resp.status == "success"
    assert resp.chart_type == "none"  # one value: the LLM's "bar" is overridden


def test_synthesis_failure_falls_back(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply(GOOD_SQL), LLMError("boom")])
    resp = run_agent(tiny_dataset, QUESTION, llm)

    assert resp.status == "success"  # the data is still returned
    assert "3 rows" in resp.answer


def test_zero_rows_skip_synthesis(tiny_dataset, make_llm, gen_reply):
    llm = make_llm([gen_reply("SELECT * FROM orders WHERE revenue > 1000")])
    resp = run_agent(tiny_dataset, "Any orders over 1000?", llm)

    assert resp.status == "success"
    assert resp.result.row_count == 0
    assert "no rows" in resp.answer.lower()
    assert resp.chart_type == "none"
    assert len(llm.calls) == 1


def test_rate_limit_propagates_and_is_not_an_attempt(tiny_dataset, make_llm):
    llm = make_llm([LLMRateLimitError("slow down", retry_after=3.0)])
    with pytest.raises(LLMRateLimitError):
        run_agent(tiny_dataset, QUESTION, llm)