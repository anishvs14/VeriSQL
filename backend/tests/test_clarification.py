import pytest

import app.routers.ask as ask_module
from app.config import settings
from app.services.agent import run_agent
from app.services.ingestion import ingest_csv

TWO_DATES_CSV = (
    "order_date,ship_date,revenue\n"
    "2024-01-05,2024-01-07,10.0\n"
    "2024-02-01,2024-02-04,20.0\n"
)


@pytest.fixture()
def two_dates_dataset(tmp_path, monkeypatch) -> str:
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    csv_path = tmp_path / "dates.csv"
    csv_path.write_text(TWO_DATES_CSV, encoding="utf-8", newline="\n")
    ingest_csv(csv_path, dataset_id="dates", display_name="Dates", table_name="orders")
    return "dates"


def test_ambiguous_term_asks_without_calling_the_llm(two_dates_dataset, make_llm):
    llm = make_llm([])  # any LLM call would raise AssertionError
    resp = run_agent(two_dates_dataset, "revenue by date", llm)

    assert resp.status == "needs_clarification"
    assert resp.clarification_term == "date"
    assert resp.clarification_options == ["order_date", "ship_date"]
    assert resp.answer == resp.clarifying_question
    assert resp.attempts == []
    assert resp.sql is None and resp.result is None
    assert llm.calls == []


def test_clarified_question_proceeds_to_the_llm(two_dates_dataset, make_llm, gen_reply):
    sql = "SELECT order_date, SUM(revenue) AS total FROM orders GROUP BY order_date ORDER BY order_date"
    llm = make_llm([gen_reply(sql, "line"), "Revenue was 10 in January and 20 in February."])
    resp = run_agent(two_dates_dataset, "revenue by order_date", llm)

    assert resp.status == "success"
    assert resp.chart_type == "line"
    assert len(resp.attempts) == 1


def test_term_hints_reach_the_prompt(tiny_dataset, make_llm, gen_reply):
    sql = "SELECT category, SUM(revenue) AS total FROM orders GROUP BY category"
    llm = make_llm([gen_reply(sql), "Games lead."])
    run_agent(tiny_dataset, "revnue by category", llm)

    prompt = llm.calls[0]["messages"][1]["content"]
    assert '"revnue" -> column revenue' in prompt
    assert "Term hints" in prompt


def test_ask_endpoint_returns_clarification(client, make_llm, monkeypatch):
    llm = make_llm([])
    monkeypatch.setattr(ask_module, "get_llm_provider", lambda: llm)

    resp = client.post("/datasets/demo_sales/ask", json={"question": "Show revenue by date"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "needs_clarification"
    assert body["clarification_term"] == "date"
    assert body["clarification_options"] == ["order_date", "ship_date"]
    assert body["attempts"] == []
    assert llm.calls == []