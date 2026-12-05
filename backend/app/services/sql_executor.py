"""Safe query executor: validate -> open locked-down read-only DuckDB -> run with a timeout.

Every call opens its own short-lived connection, so a cancelled or crashing query can never
affect other requests. The connection layers (read_only, no external access, locked config,
memory cap) are independent of the validator: if the validator ever has a bug, the engine
still refuses to write or read files.
"""
import math
import threading
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import duckdb
from pydantic import BaseModel

from app.config import settings
from app.services.dataset_store import db_path_for, load_profile
from app.services.sql_validator import SQLGuardrailError, validate_sql

MAX_CELL_CHARS = 500  # cap long text cells so one giant value can't flood a prompt or the UI
MAX_ERROR_CHARS = 600


class SQLExecutionError(SQLGuardrailError):
    """DuckDB rejected or failed the query (bad column, type error, ...). Retry-able by the LLM."""


class SQLTimeoutError(SQLExecutionError):
    """The query exceeded the time limit and was cancelled."""


class QueryResult(BaseModel):
    columns: list[str]
    rows: list[list[Any]]  # JSON-safe values only
    row_count: int
    possibly_truncated: bool  # True when we hit the row cap, so more rows may exist
    executed_sql: str  # the validated SQL that actually ran (includes the forced LIMIT)
    elapsed_ms: int


def to_jsonable(value: Any) -> Any:
    """Convert a DuckDB cell into something json.dumps / Pydantic can handle."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime)):  # datetime is a subclass of date
        return value.isoformat()
    return str(value)[:MAX_CELL_CHARS]


def open_readonly_connection(dataset_id: str) -> duckdb.DuckDBPyConnection:
    """Open the dataset file read-only with external access disabled and config locked."""
    con = duckdb.connect(
        str(db_path_for(dataset_id)),  # validates dataset_id (no path traversal)
        read_only=True,
        config={
            "enable_external_access": "false",  # blocks read_csv('...'), COPY, INSTALL, http, ...
            "memory_limit": settings.duckdb_memory_limit,
            "threads": "2",
        },
    )
    try:
        con.execute("SET lock_configuration = true")  # SQL can no longer undo the settings above
    except Exception:
        con.close()
        raise
    return con


def run_safe_query(
    dataset_id: str,
    sql: str,
    *,
    timeout_s: float | None = None,
    max_rows: int | None = None,
) -> QueryResult:
    """Validate and execute one SELECT. Raises SQLValidationError, SQLExecutionError,
    SQLTimeoutError (all SQLGuardrailError) or DatasetNotFoundError."""
    timeout = timeout_s if timeout_s is not None else settings.query_timeout_seconds
    limit = max_rows if max_rows is not None else settings.max_result_rows

    profile = load_profile(dataset_id)  # raises DatasetNotFoundError for unknown ids
    validated = validate_sql(sql, {profile.table_name}, max_rows=limit)

    con = open_readonly_connection(dataset_id)
    timed_out = threading.Event()

    def _cancel() -> None:
        timed_out.set()
        try:
            con.interrupt()  # DuckDB cancels the running query cooperatively
        except Exception:
            pass  # connection already closed: nothing to cancel

    timer = threading.Timer(timeout, _cancel)
    timer.daemon = True
    started = time.perf_counter()
    timer.start()
    try:
        cursor = con.execute(validated.sql)
        columns = [d[0] for d in cursor.description]
        raw_rows = cursor.fetchmany(limit)
    except duckdb.Error as exc:
        if timed_out.is_set():
            raise SQLTimeoutError(
                f"The query ran longer than the {timeout:g}s time limit and was cancelled; "
                "try a simpler query."
            ) from exc
        raise SQLExecutionError(str(exc)[:MAX_ERROR_CHARS]) from exc
    finally:
        timer.cancel()
        con.close()

    rows = [[to_jsonable(v) for v in row] for row in raw_rows]
    return QueryResult(
        columns=columns,
        rows=rows,
        row_count=len(rows),
        possibly_truncated=len(rows) >= limit,
        executed_sql=validated.sql,
        elapsed_ms=int((time.perf_counter() - started) * 1000),
    )