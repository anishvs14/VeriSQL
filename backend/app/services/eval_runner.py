"""Evaluation harness: run the agent over gold questions and compare EXECUTED result sets.

Correctness means the agent's result matches the gold SQL's result (never the SQL text). Because
the agent stops at the first successful query, a query that runs but returns the wrong data is a
final failure ("wrong_result"), so: first-pass correct = correct AND solved on attempt 1;
post-retry correct = correct at the end.

Free-tier friendly: every finished question is cached in a JSON file (a failed run resumes where
it stopped), rate limits are retried with exponential backoff, and runs pause between questions.
"""
import hashlib
import itertools
import json
import logging
import os
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Literal

from pydantic import BaseModel, Field, model_validator

from app.agent_models import AgentResponse
from app.config import BASE_DIR, settings
from app.services.agent import run_agent
from app.services.llm_client import LLMError, LLMProvider, LLMRateLimitError
from app.services.prompts import SQL_SYSTEM_PROMPT
from app.services.sql_executor import QueryResult, run_safe_query

logger = logging.getLogger(__name__)

EVAL_DIR = BASE_DIR / "eval"  # backend/eval (committed)
GOLD_PATH = EVAL_DIR / "gold_questions.json"
RESULTS_PATH = EVAL_DIR / "eval_results.json"  # committed snapshot, served by GET /eval/results

MAX_COLUMN_MAPPINGS = 5000  # cap on column-assignment attempts when comparing results
MAX_BACKOFF_SECONDS = 60.0

Outcome = Literal[
    "correct",
    "wrong_result",
    "gave_up",
    "clarification_ok",
    "clarification_missing",
    "unexpected_clarification",
]


class EvalAborted(Exception):
    """The run stopped early (rate limit persisted, LLM error). Finished questions are cached."""


class GoldQuestion(BaseModel):
    id: str
    question: str
    gold_sql: str | None = None  # required unless the question should trigger a clarification
    expected_status: Literal["success", "needs_clarification"] = "success"
    ordered: bool = False  # True: row order matters (rankings, top-N)
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _success_needs_gold_sql(self) -> "GoldQuestion":
        if self.expected_status == "success" and not self.gold_sql:
            raise ValueError(f"Question {self.id!r} needs gold_sql")
        return self


class QuestionResult(BaseModel):
    id: str
    question: str
    tags: list[str] = Field(default_factory=list)
    expected_status: str
    outcome: Outcome
    correct: bool
    first_pass_correct: bool
    attempts: int
    attempt_statuses: list[str]
    failure_type: str | None = None
    sql: str | None = None
    answer: str | None = None
    elapsed_ms: int = 0
    signature: str  # hash of everything that should invalidate a cached result


class EvalMetrics(BaseModel):
    total_questions: int
    answerable_questions: int
    first_pass_accuracy: float | None  # share of answerable questions correct on attempt 1
    post_retry_accuracy: float | None  # share correct at the end (after retries)
    recovered_by_retry: int  # correct, but only after at least one retry
    avg_attempts: float | None  # over answerable questions
    clarification_questions: int
    clarification_accuracy: float | None
    failure_types: dict[str, int]
    accuracy_by_tag: dict[str, float]  # post-retry accuracy per tag (answerable questions)


class EvalReport(BaseModel):
    generated_at: str
    dataset_id: str
    model: str
    metrics: EvalMetrics
    results: list[QuestionResult]


# --------------------------------------------------------------------------- gold questions


def load_gold_questions(path: Path | None = None) -> list[GoldQuestion]:
    raw = json.loads((path or GOLD_PATH).read_text(encoding="utf-8"))
    questions = [GoldQuestion.model_validate(item) for item in raw]
    ids = [q.id for q in questions]
    if len(set(ids)) != len(ids):
        raise ValueError("Gold question ids must be unique")
    return questions


# --------------------------------------------------------------------------- result comparison


def _norm_cell(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 2)  # 3 == 3.0, and float noise below 0.01 is ignored
    return str(value).strip()


def results_match(gold: QueryResult, actual: QueryResult, ordered: bool = False) -> bool:
    """True if `actual` contains the gold data. Column names and order are ignored, and extra
    columns are allowed: some assignment of gold columns to distinct actual columns must
    reproduce the gold rows (as a multiset, or in order when `ordered`)."""
    if gold.row_count != actual.row_count:
        return False
    n_gold, n_actual = len(gold.columns), len(actual.columns)
    if n_actual < n_gold:
        return False

    gold_rows = [tuple(_norm_cell(v) for v in row) for row in gold.rows]
    actual_rows = [tuple(_norm_cell(v) for v in row) for row in actual.rows]
    mappings = itertools.islice(itertools.permutations(range(n_actual), n_gold), MAX_COLUMN_MAPPINGS)
    for indexes in mappings:
        projected = [tuple(row[i] for i in indexes) for row in actual_rows]
        if ordered:
            if projected == gold_rows:
                return True
        elif Counter(projected) == Counter(gold_rows):
            return True
    return False


# --------------------------------------------------------------------------- scoring + metrics


def score_response(
    q: GoldQuestion,
    response: AgentResponse,
    dataset_id: str,
    signature: str,
    elapsed_ms: int,
) -> QuestionResult:
    statuses = [a.status for a in response.attempts]
    common = dict(
        id=q.id,
        question=q.question,
        tags=q.tags,
        expected_status=q.expected_status,
        attempts=len(statuses),
        attempt_statuses=statuses,
        sql=response.sql,
        answer=response.answer,
        elapsed_ms=elapsed_ms,
        signature=signature,
    )

    if q.expected_status == "needs_clarification":
        ok = response.status == "needs_clarification"
        return QuestionResult(
            **common,
            outcome="clarification_ok" if ok else "clarification_missing",
            correct=ok,
            first_pass_correct=ok,
            failure_type=None if ok else "clarification_missing",
        )

    if response.status == "needs_clarification":
        return QuestionResult(
            **common,
            outcome="unexpected_clarification",
            correct=False,
            first_pass_correct=False,
            failure_type="unexpected_clarification",
        )

    if response.status == "failed":
        last = statuses[-1] if statuses else "unknown"
        return QuestionResult(
            **common,
            outcome="gave_up",
            correct=False,
            first_pass_correct=False,
            failure_type=f"gave_up_{last}",
        )

    gold = run_safe_query(dataset_id, q.gold_sql)
    correct = results_match(gold, response.result, q.ordered)
    return QuestionResult(
        **common,
        outcome="correct" if correct else "wrong_result",
        correct=correct,
        first_pass_correct=correct and len(statuses) == 1,
        failure_type=None if correct else "wrong_result",
    )


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 3) if denominator else None


def compute_metrics(results: list[QuestionResult]) -> EvalMetrics:
    answerable = [r for r in results if r.expected_status == "success"]
    clarifications = [r for r in results if r.expected_status == "needs_clarification"]

    tag_totals: Counter = Counter()
    tag_correct: Counter = Counter()
    for r in answerable:
        for tag in r.tags:
            tag_totals[tag] += 1
            tag_correct[tag] += int(r.correct)

    attempts = [r.attempts for r in answerable if r.attempts > 0]
    return EvalMetrics(
        total_questions=len(results),
        answerable_questions=len(answerable),
        first_pass_accuracy=_ratio(sum(r.first_pass_correct for r in answerable), len(answerable)),
        post_retry_accuracy=_ratio(sum(r.correct for r in answerable), len(answerable)),
        recovered_by_retry=sum(1 for r in answerable if r.correct and r.attempts > 1),
        avg_attempts=round(sum(attempts) / len(attempts), 2) if attempts else None,
        clarification_questions=len(clarifications),
        clarification_accuracy=_ratio(sum(r.correct for r in clarifications), len(clarifications)),
        failure_types=dict(Counter(r.failure_type for r in results if r.failure_type)),
        accuracy_by_tag={t: round(tag_correct[t] / tag_totals[t], 3) for t in sorted(tag_totals)},
    )


# --------------------------------------------------------------------------- cache + report I/O


def cache_path() -> Path:
    return settings.data_dir / "eval" / "eval_cache.json"


def _load_cache(path: Path) -> dict[str, QuestionResult]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {key: QuestionResult.model_validate(value) for key, value in raw.items()}
    except (ValueError, OSError, AttributeError):
        logger.warning("eval cache at %s is unreadable; starting fresh", path)
        return {}


def _write_json_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)  # a crash mid-write can't corrupt the existing file


def _save_cache(path: Path, cache: dict[str, QuestionResult]) -> None:
    payload = {key: value.model_dump() for key, value in cache.items()}
    _write_json_atomic(path, json.dumps(payload, indent=2, ensure_ascii=False))


def save_report(report: EvalReport, path: Path | None = None) -> None:
    _write_json_atomic(path or RESULTS_PATH, report.model_dump_json(indent=2))


def load_report(path: Path | None = None) -> EvalReport | None:
    target = path or RESULTS_PATH
    if not target.exists():
        return None
    try:
        return EvalReport.model_validate_json(target.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return None


# --------------------------------------------------------------------------- the run


def _signature(q: GoldQuestion, model: str) -> str:
    """Cached results are reused only if question, gold SQL, model and SQL prompt are unchanged."""
    parts = [q.question, q.gold_sql or "", q.expected_status, str(q.ordered), model, SQL_SYSTEM_PROMPT]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]


def _run_with_backoff(fn: Callable, *, max_retries: int, base_delay: float, sleep: Callable):
    """Retry on rate limits: wait max(Retry-After, base * 2^n), capped. Other errors propagate."""
    attempt = 0
    while True:
        try:
            return fn()
        except LLMRateLimitError as exc:
            if attempt >= max_retries:
                raise EvalAborted(
                    f"Rate limit persisted after {max_retries} retries. "
                    "Finished questions are cached; rerun to resume."
                ) from exc
            delay = min(max(exc.retry_after or 0.0, base_delay * (2**attempt)), MAX_BACKOFF_SECONDS)
            logger.warning("rate limited; waiting %.1fs (retry %d/%d)", delay, attempt + 1, max_retries)
            sleep(delay)
            attempt += 1


def run_eval(
    dataset_id: str,
    provider: LLMProvider,
    *,
    questions: list[GoldQuestion] | None = None,
    cache_file: Path | None = None,
    results_file: Path | None = None,
    delay_seconds: float = 2.0,
    max_backoff_retries: int = 5,
    base_backoff_seconds: float = 2.0,
    use_cache: bool = True,
    sleep: Callable[[float], None] = time.sleep,
    on_progress: Callable[[int, int, QuestionResult, bool], None] | None = None,
) -> EvalReport:
    questions = questions if questions is not None else load_gold_questions()
    cache_file = cache_file or cache_path()
    model = str(getattr(provider, "model", provider.name))
    cache = _load_cache(cache_file) if use_cache else {}

    results: list[QuestionResult] = []
    for index, q in enumerate(questions):
        signature = _signature(q, model)
        cached = cache.get(q.id)
        from_cache = cached is not None and cached.signature == signature
        if from_cache:
            result = cached
        else:
            started = time.perf_counter()
            try:
                response = _run_with_backoff(
                    lambda: run_agent(dataset_id, q.question, provider),
                    max_retries=max_backoff_retries,
                    base_delay=base_backoff_seconds,
                    sleep=sleep,
                )
            except LLMError as exc:  # not a rate limit (those are retried above): stop the run
                raise EvalAborted(f"LLM error, stopping: {exc}") from exc
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            result = score_response(q, response, dataset_id, signature, elapsed_ms)
            cache[q.id] = result
            _save_cache(cache_file, cache)  # after EVERY question, so a crash loses nothing

        results.append(result)
        if on_progress:
            on_progress(index + 1, len(questions), result, from_cache)
        if not from_cache and delay_seconds > 0 and index < len(questions) - 1:
            sleep(delay_seconds)  # be gentle with the free tier

    report = EvalReport(
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        dataset_id=dataset_id,
        model=model,
        metrics=compute_metrics(results),
        results=results,
    )
    if results_file is not None:
        save_report(report, results_file)
    return report