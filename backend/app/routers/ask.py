"""POST /datasets/{dataset_id}/ask -> run the agent."""
import math

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.agent_models import AgentResponse
from app.services.agent import run_agent
from app.services.dataset_store import DatasetNotFoundError, load_profile
from app.services.llm_client import (
    LLMConfigError,
    LLMError,
    LLMRateLimitError,
    get_llm_provider,
)

router = APIRouter(prefix="/datasets", tags=["ask"])


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@router.post("/{dataset_id}/ask", response_model=AgentResponse)
async def ask(dataset_id: str, body: AskRequest) -> AgentResponse:
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="The question is empty.")

    try:
        load_profile(dataset_id)  # fast 404 before we build a provider
        provider = get_llm_provider()
        # The agent blocks (HTTP calls + DuckDB), so keep it off the event loop.
        return await run_in_threadpool(run_agent, dataset_id, question, provider)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except LLMConfigError as exc:  # before LLMError (its parent class)
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LLMRateLimitError as exc:
        headers = {}
        if exc.retry_after:
            headers["Retry-After"] = str(math.ceil(exc.retry_after))
        raise HTTPException(status_code=429, detail=str(exc), headers=headers) from exc
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc