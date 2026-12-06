import app.routers.ask as ask_module
from app.config import settings
from app.services.llm_client import LLMRateLimitError

DEMO_SQL = (
    "SELECT category, SUM(total_revenue) AS revenue FROM sales "
    "GROUP BY category ORDER BY revenue DESC"
)


def _post(client, question: str, dataset_id: str = "demo_sales"):
    return client.post(f"/datasets/{dataset_id}/ask", json={"question": question})


def test_ask_success(client, make_llm, gen_reply, monkeypatch):
    llm = make_llm([gen_reply(DEMO_SQL), "Clothing and Electronics lead revenue."])
    monkeypatch.setattr(ask_module, "get_llm_provider", lambda: llm)

    resp = _post(client, "Revenue by category?")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "success"
    assert body["answer"] == "Clothing and Electronics lead revenue."
    assert body["chart_type"] == "bar"
    assert body["attempts"][0]["status"] == "success"
    assert body["result"]["columns"] == ["category", "revenue"]
    assert body["result"]["row_count"] == 5


def test_ask_unknown_dataset_is_404(client):
    assert _post(client, "anything", dataset_id="nope").status_code == 404


def test_ask_without_api_key_is_503(client, monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "")
    resp = _post(client, "Revenue by category?")
    assert resp.status_code == 503
    assert "GROQ_API_KEY" in resp.json()["detail"]


def test_ask_rate_limit_is_429_with_retry_after(client, make_llm, monkeypatch):
    llm = make_llm([LLMRateLimitError("slow down", retry_after=7.0)])
    monkeypatch.setattr(ask_module, "get_llm_provider", lambda: llm)

    resp = _post(client, "Revenue by category?")
    assert resp.status_code == 429
    assert resp.headers["retry-after"] == "7"


def test_ask_rejects_empty_question(client):
    assert client.post("/datasets/demo_sales/ask", json={"question": ""}).status_code == 422
    assert client.post("/datasets/demo_sales/ask", json={"question": "   "}).status_code == 422