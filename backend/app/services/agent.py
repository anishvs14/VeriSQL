"""Self-correcting text-to-SQL agent.

Flow: match question terms to the schema (fuzzy, no LLM) -> if a term is truly ambiguous, ask a
clarifying question and stop -> otherwise ask the LLM for SQL -> validate + execute (Part 2
guardrails) -> on any failure send the failed SQL and the exact error back and try again, up to
1 + max_sql_retries attempts. After a success, a second LLM call turns the top result rows into a
plain-English answer.

LLMError (rate limit, timeout, bad key) is NOT caught around generation: infrastructure
problems are not the model's mistakes, so they don't use up attempts. The API layer maps them.
"""
import logging
import re
import time

from pydantic import ValidationError

from app.agent_models import AgentResponse, Attempt, AttemptStatus, ChartType, SQLGeneration
from app.config import settings
from app.services.context_builder import build_schema_context
from app.services.dataset_store import load_profile
from app.services.llm_client import LLMError, LLMProvider
from app.services.matcher import match_question
from app.services.prompts import (
    ANSWER_SYSTEM_PROMPT,
    SQL_SYSTEM_PROMPT,
    build_answer_user_prompt,
    build_sql_user_prompt,
)
from app.services.sql_executor import (
    QueryResult,
    SQLExecutionError,
    SQLTimeoutError,
    run_safe_query,
)
from app.services.sql_validator import SQLValidationError

logger = logging.getLogger(__name__)

NO_ROWS_ANSWER = (
    "The query ran successfully but returned no rows, so nothing in the data matches this question."
)


def parse_generation(raw: str) -> SQLGeneration:
    """Parse the model's reply. Tolerates ```json fences and chatter around the JSON object."""
    text = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        text = text[start : end + 1]
    return SQLGeneration.model_validate_json(text)  # invalid JSON also raises ValidationError


def _describe_validation_error(exc: ValidationError) -> str:
    problems = []
    for err in exc.errors()[:3]:
        where = ".".join(str(part) for part in err["loc"]) or "reply"
        problems.append(f"{where}: {err['msg']}")
    return "Problems: " + "; ".join(problems)


def _first_line(text: str | None) -> str:
    lines = (text or "-").strip().splitlines()
    return lines[0] if lines else "-"


def finalize_chart_type(suggested: ChartType, result: QueryResult) -> ChartType:
    """Sanity-check the LLM's chart suggestion against the actual result shape."""
    if result.row_count == 0:
        return "none"
    if result.row_count == 1 and len(result.columns) == 1:
        return "none"  # a single value needs no chart
    if result.row_count == 1 or len(result.columns) < 2:
        return "table"
    first_row = result.rows[0]
    has_numeric = any(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in first_row[1:]
    )
    if suggested in ("bar", "line", "pie", "scatter") and has_numeric:
        if suggested == "pie" and result.row_count > 8:
            return "bar"  # too many slices to read
        return suggested
    return "table"


def synthesize_answer(provider: LLMProvider, question: str, result: QueryResult) -> str:
    """Plain-English answer from the top rows. Never fails the request if the LLM does."""
    if result.row_count == 0:
        return NO_ROWS_ANSWER
    plural = "" if result.row_count == 1 else "s"
    fallback = f"The query returned {result.row_count} row{plural}. See the table for details."
    try:
        text = provider.complete(
            [
                {"role": "system", "content": ANSWER_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": build_answer_user_prompt(question, result.executed_sql, result),
                },
            ],
            json_mode=False,
            max_tokens=400,
        )
    except LLMError as exc:
        logger.warning("answer synthesis failed, using fallback: %s", exc)
        return fallback
    return text.strip() or fallback


def run_agent(
    dataset_id: str,
    question: str,
    provider: LLMProvider,
    *,
    max_retries: int | None = None,
) -> AgentResponse:
    retries = settings.max_sql_retries if max_retries is None else max_retries
    max_attempts = 1 + max(0, retries)

    profile = load_profile(dataset_id)  # raises DatasetNotFoundError

    # Step 0 (no LLM call): map question words to columns/values; ask instead of guessing.
    matches = match_question(question, profile)
    if matches.ambiguities:
        ambiguity = matches.ambiguities[0]  # one question at a time
        logger.info("clarification needed: %s -> %s", ambiguity.term, ambiguity.options)
        return AgentResponse(
            question=question,
            status="needs_clarification",
            answer=ambiguity.question,
            chart_type="none",
            attempts=[],
            clarifying_question=ambiguity.question,
            clarification_term=ambiguity.term,
            clarification_options=ambiguity.options,
        )
    schema_context = build_schema_context(profile, matches)

    attempts: list[Attempt] = []
    result: QueryResult | None = None
    chart: ChartType = "table"

    for number in range(1, max_attempts + 1):
        started = time.perf_counter()
        # Every attempt so far has failed (we stop at the first success), so all are fed back.
        prompt = build_sql_user_prompt(schema_context, question, attempts)
        raw = provider.complete(
            [
                {"role": "system", "content": SQL_SYSTEM_PROMPT},
                {"role": "user", "content": prompt},
            ],
            json_mode=True,
            max_tokens=800,
        )

        thought: str | None = None
        sql: str | None = None
        status: AttemptStatus = "llm_output_error"
        error: str | None = None
        row_count: int | None = None

        try:
            generation = parse_generation(raw)
        except ValidationError as exc:
            error = (
                "Your reply was not valid JSON with the keys thought_process, sql_query, "
                "chart_type. " + _describe_validation_error(exc)
            )
        else:
            thought, sql = generation.thought_process, generation.sql_query
            try:
                result = run_safe_query(dataset_id, sql)
                status, row_count, chart = "success", result.row_count, generation.chart_type
            except SQLValidationError as exc:
                status, error = "validation_error", str(exc)
            except SQLTimeoutError as exc:  # before SQLExecutionError (its parent class)
                status, error = "timeout", str(exc)
            except SQLExecutionError as exc:
                status, error = "execution_error", str(exc)

        attempt = Attempt(
            attempt=number,
            thought_process=thought,
            sql=sql,
            status=status,
            error=error,
            row_count=row_count,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
        )
        attempts.append(attempt)
        logger.info(
            "attempt %d/%d status=%s rows=%s ms=%d sql=%s error=%s",
            number,
            max_attempts,
            status,
            row_count,
            attempt.elapsed_ms,
            " ".join((sql or "-").split()),
            _first_line(error),
        )
        if status == "success":
            break

    if result is None:  # every attempt failed
        return AgentResponse(
            question=question,
            status="failed",
            answer=(
                f"I couldn't produce a working query after {len(attempts)} attempts. "
                f"The last error was: {_first_line(attempts[-1].error)}"
            ),
            chart_type="none",
            attempts=attempts,
        )

    return AgentResponse(
        question=question,
        status="success",
        answer=synthesize_answer(provider, question, result),
        sql=result.executed_sql,
        chart_type=finalize_chart_type(chart, result),
        result=result,
        attempts=attempts,
    )