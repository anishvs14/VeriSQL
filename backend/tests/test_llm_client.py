import json

import httpx
import pytest

from app.config import settings
from app.services.llm_client import (
    GroqProvider,
    LLMConfigError,
    LLMError,
    LLMRateLimitError,
    get_llm_provider,
)

MESSAGES = [{"role": "system", "content": "sys"}, {"role": "user", "content": "hi"}]


def make_provider(handler) -> GroqProvider:
    """A GroqProvider whose HTTP traffic goes to `handler` instead of the network."""
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return GroqProvider("test-key", "test-model", client=client)


def test_sends_expected_request_and_parses_reply():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})

    provider = make_provider(handler)
    assert provider.complete(MESSAGES, json_mode=True, max_tokens=123) == "hello"
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"]["model"] == "test-model"
    assert seen["body"]["messages"] == MESSAGES
    assert seen["body"]["max_tokens"] == 123
    assert seen["body"]["response_format"] == {"type": "json_object"}

    provider.complete(MESSAGES, json_mode=False)
    assert "response_format" not in seen["body"]


def test_rate_limit_maps_to_typed_error_with_retry_after():
    def handler(request):
        return httpx.Response(429, headers={"retry-after": "7"}, json={"error": {"message": "slow"}})

    with pytest.raises(LLMRateLimitError) as exc_info:
        make_provider(handler).complete(MESSAGES)
    assert exc_info.value.retry_after == 7.0


def test_bad_api_key_is_a_clear_non_rate_limit_error():
    def handler(request):
        return httpx.Response(401, json={"error": {"message": "invalid key"}})

    with pytest.raises(LLMError, match="API key") as exc_info:
        make_provider(handler).complete(MESSAGES)
    assert not isinstance(exc_info.value, LLMRateLimitError)


def test_provider_error_message_is_surfaced():
    def handler(request):
        return httpx.Response(400, json={"error": {"message": "model decommissioned"}})

    with pytest.raises(LLMError, match="model decommissioned"):
        make_provider(handler).complete(MESSAGES)


def test_network_failure_becomes_llm_error():
    def handler(request):
        raise httpx.ConnectError("boom")

    with pytest.raises(LLMError, match="Could not reach"):
        make_provider(handler).complete(MESSAGES)


def test_get_provider_requires_api_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "")
    with pytest.raises(LLMConfigError, match="GROQ_API_KEY"):
        get_llm_provider()


def test_get_provider_rejects_unknown_provider(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "nonsense")
    with pytest.raises(LLMConfigError, match="nonsense"):
        get_llm_provider()


def test_get_provider_builds_groq(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "k")
    assert isinstance(get_llm_provider(), GroqProvider)