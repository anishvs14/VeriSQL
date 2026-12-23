"""Pydantic models for the agent: what the LLM returns, the attempt trace, the final response.

Kept separate from models.py because AgentResponse embeds QueryResult (from sql_executor),
and models.py must stay importable by dataset_store without a circular import.
"""
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.services.sql_executor import QueryResult

ChartType = Literal["bar", "line", "pie", "scatter", "table", "none"]
CHART_TYPES = ("bar", "line", "pie", "scatter", "table", "none")

AttemptStatus = Literal[
    "success", "validation_error", "execution_error", "timeout", "llm_output_error"
]


class SQLGeneration(BaseModel):
    """The JSON object the LLM must return."""

    thought_process: str = ""  # missing reasoning shouldn't waste a retry
    sql_query: str = Field(min_length=1)
    chart_type: ChartType = "table"

    @field_validator("chart_type", mode="before")
    @classmethod
    def _unknown_chart_becomes_table(cls, value):
        # A made-up chart name is cosmetic, so never burn a retry on it.
        if isinstance(value, str) and value.strip().lower() in CHART_TYPES:
            return value.strip().lower()
        return "table"


class Attempt(BaseModel):
    """One entry in the attempt trace (shown in the UI, fed back to the LLM when it fails)."""

    attempt: int  # 1-based
    thought_process: str | None = None
    sql: str | None = None  # the SQL exactly as the LLM wrote it
    status: AttemptStatus
    error: str | None = None
    row_count: int | None = None
    elapsed_ms: int = 0


class AgentResponse(BaseModel):
    question: str
    # "needs_clarification": a question term matched several columns, so we ask instead of guessing.
    status: Literal["success", "failed", "needs_clarification"]
    answer: str  # for needs_clarification this equals clarifying_question
    sql: str | None = None  # the validated SQL that actually ran (success only)
    chart_type: ChartType = "none"
    result: QueryResult | None = None
    attempts: list[Attempt]
    # Only set when status == "needs_clarification". The UI shows the options as buttons and
    # re-asks the question with `clarification_term` replaced by the chosen option.
    clarifying_question: str | None = None
    clarification_term: str | None = None
    clarification_options: list[str] = Field(default_factory=list)