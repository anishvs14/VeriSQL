import json

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services.ingestion import ingest_csv

TINY_CSV = (
    "order_id,order_date,category,revenue\n"
    "1,2024-01-05,Books,10.0\n"
    "2,2024-01-06,Books,20.0\n"
    "3,2024-02-01,Games,30.0\n"
    "4,2024-02-02,Games,40.0\n"
    "5,2024-02-03,Toys,50.0\n"
)


class ScriptedProvider:
    """Fake LLM for tests: returns queued replies in order. An Exception in the queue is raised."""

    name = "scripted"

    def __init__(self, replies: list) -> None:
        self.replies = list(replies)
        self.calls: list[dict] = []  # every call is recorded so tests can inspect prompts

    def complete(self, messages, *, json_mode=False, temperature=0.0, max_tokens=800) -> str:
        self.calls.append({"messages": messages, "json_mode": json_mode})
        if not self.replies:
            raise AssertionError("ScriptedProvider ran out of replies")
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # Each test gets its own empty data dir; the lifespan rebuilds the demo dataset inside it.
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    with TestClient(app) as test_client:  # `with` is required so startup/lifespan runs
        yield test_client


@pytest.fixture()
def tiny_dataset(tmp_path, monkeypatch) -> str:
    """A 5-row dataset (table name: orders) with known values. Returns its dataset_id."""
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    csv_path = tmp_path / "tiny.csv"
    csv_path.write_text(TINY_CSV, encoding="utf-8", newline="\n")
    ingest_csv(csv_path, dataset_id="tiny", display_name="Tiny", table_name="orders")
    return "tiny"


@pytest.fixture()
def make_llm():
    """make_llm([reply1, reply2, ...]) -> a ScriptedProvider."""
    return ScriptedProvider


@pytest.fixture()
def gen_reply():
    """gen_reply(sql, chart_type) -> the JSON string a well-behaved LLM would return."""

    def _make(sql: str, chart_type: str = "bar") -> str:
        return json.dumps(
            {"thought_process": "test reasoning", "sql_query": sql, "chart_type": chart_type}
        )

    return _make