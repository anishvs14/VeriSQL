import app.routers.ask as ask_module
from app.services.llm_client import LLMRateLimitError

ORIGIN = "http://localhost:5173"  # the Vite dev server


def test_allowed_origin_gets_cors_headers(client):
    resp = client.get("/health", headers={"Origin": ORIGIN})
    assert resp.headers["access-control-allow-origin"] == ORIGIN


def test_unknown_origin_gets_no_cors_headers(client):
    resp = client.get("/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in resp.headers


def test_retry_after_is_exposed_to_the_browser_on_429(client, make_llm, monkeypatch):
    llm = make_llm([LLMRateLimitError("slow", retry_after=7.0)])
    monkeypatch.setattr(ask_module, "get_llm_provider", lambda: llm)

    resp = client.post("/datasets/demo_sales/ask", json={"question": "revenue by category"}, headers={"Origin": ORIGIN})
    assert resp.status_code == 429
    assert resp.headers["retry-after"] == "7"
    assert "Retry-After" in resp.headers["access-control-expose-headers"]