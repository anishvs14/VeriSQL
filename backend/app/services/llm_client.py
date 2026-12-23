"""LLM provider interface + Groq implementation.

The agent depends only on LLMProvider.complete(). To add Gemini later: write a GeminiProvider
with the same method and add a branch in get_llm_provider().
"""
from typing import Protocol

import httpx

from app.config import settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


class LLMError(Exception):
    """Any LLM failure. The message is safe to show to users (never contains the API key)."""


class LLMConfigError(LLMError):
    """Provider not configured (missing key, unknown provider name)."""


class LLMRateLimitError(LLMError):
    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after  # seconds, if the provider told us


class LLMProvider(Protocol):
    name: str

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int = 4096,
    ) -> str:
        """Send chat messages ([{'role': ..., 'content': ...}]) and return the reply text."""
        ...


def _error_message(resp: httpx.Response) -> str:
    try:
        return str(resp.json()["error"]["message"])[:300]
    except (ValueError, KeyError, TypeError):
        return resp.text[:300]


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        return float(resp.headers.get("retry-after", ""))
    except ValueError:
        return None


class GroqProvider:
    name = "groq"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        timeout: float = 30.0,
        client: httpx.Client | None = None,  # injectable so tests can use httpx.MockTransport
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self._client = client

    def complete(
        self,
        messages: list[dict[str, str]],
        *,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int = 4096
    ) -> str:
        payload: dict = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        # if json_mode:
        #     # Groq's JSON mode needs the word "JSON" somewhere in the prompt (our system prompt has it).
        #     payload["response_format"] = {"type": "json_object"}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        if "gpt-oss" in self.model:
            payload["reasoning_effort"] = "low"
        try:
            if self._client is not None:
                resp = self._client.post(GROQ_URL, json=payload, headers=headers)
            else:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.post(GROQ_URL, json=payload, headers=headers)
        except httpx.TimeoutException as exc:  # must come before HTTPError (its parent class)
            raise LLMError("The LLM request timed out. Please try again.") from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"Could not reach the LLM service ({type(exc).__name__}).") from exc

        if resp.status_code == 429:
            raise LLMRateLimitError(
                "The LLM rate limit was reached. Wait a moment and try again.",
                retry_after=_retry_after(resp),
            )
        if resp.status_code == 401:
            raise LLMError("The LLM provider rejected the API key (401). Check GROQ_API_KEY in .env.")
        if resp.status_code >= 400:
            raise LLMError(f"LLM request failed ({resp.status_code}): {_error_message(resp)}")

        try:
            content = resp.json()["choices"][0]["message"]["content"]
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError("Unexpected response format from the LLM provider.") from exc
        return content or ""


def get_llm_provider() -> LLMProvider:
    if settings.llm_provider == "groq":
        if not settings.groq_api_key:
            raise LLMConfigError("GROQ_API_KEY is not set. Add it to backend/.env (see .env.example).")
        return GroqProvider(
            settings.groq_api_key, settings.groq_model, timeout=settings.llm_timeout_seconds
        )
    raise LLMConfigError(f"Unknown LLM_PROVIDER '{settings.llm_provider}'. Supported: groq.")