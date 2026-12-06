"""AST-based SQL guardrails.

validate_sql() accepts exactly one read-only SELECT over the dataset's own tables and returns
SQL *regenerated from the AST*. Executing the regenerated text (not the raw LLM text) means
what we validated is exactly what runs, and comments / odd formatting can't smuggle anything.

Error messages are written for two readers: the end user and the LLM (Part 3 feeds them back
to the model during retries), so they say what to do instead.
"""
from dataclasses import dataclass

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from app.config import settings

DIALECT = "duckdb"
MAX_SQL_CHARS = 5000

FROM_SOURCE_MESSAGE = (
    "Table functions and file paths are not allowed. In FROM/JOIN use only the dataset's "
    "tables, CTEs defined in this query, or subqueries."
)

# Root statement types we accept. SetOperation only exists in newer sqlglot versions
# (UNION / EXCEPT / INTERSECT), so look it up defensively.
ROOT_TYPES = tuple(
    t for t in (exp.Select, exp.Union, getattr(exp, "SetOperation", None)) if t is not None
)

# Node types that must never appear anywhere in the tree. The root-type check already rejects
# these as statements; this catches them if they are hidden inside a SELECT (e.g. SELECT ... INTO).
# Looked up by name because class names differ slightly between sqlglot versions.
_FORBIDDEN_NODE_NAMES = (
    "Insert", "Update", "Delete", "Drop", "Create", "Alter", "AlterTable", "Command",
    "Pragma", "Set", "Copy", "Attach", "Detach", "Merge", "TruncateTable", "Into", "Use",
    "Transaction", "Commit", "Rollback",
)
FORBIDDEN_NODES = tuple(getattr(exp, n) for n in _FORBIDDEN_NODE_NAMES if hasattr(exp, n))

# Defense in depth on top of the table allow-list and enable_external_access=false.
BLOCKED_FUNCTION_PREFIXES = ("read_", "duckdb_", "pragma_", "sniff_")
BLOCKED_FUNCTIONS = {
    "glob", "parquet_scan", "parquet_metadata", "parquet_schema", "parquet_file_metadata",
    "csv_scan", "query", "query_table", "current_setting", "getenv", "which_secret",
    "checkpoint", "force_checkpoint",
}


class SQLGuardrailError(Exception):
    """Base class for every guardrail failure. str(exc) is safe to show to users and the LLM."""


class SQLValidationError(SQLGuardrailError):
    """The SQL was rejected before execution."""


@dataclass(frozen=True)
class ValidatedSQL:
    sql: str  # regenerated from the AST; this is what gets executed
    original_sql: str
    limit_applied: bool  # True if we added a LIMIT or lowered an oversized one


def _function_name(func: exp.Func) -> str:
    if isinstance(func, exp.Anonymous):  # functions sqlglot doesn't know by name
        return str(func.name).lower()
    return func.sql_name().lower()


def _check_forbidden_nodes(root: exp.Expression) -> None:
    bad = root.find(*FORBIDDEN_NODES) if FORBIDDEN_NODES else None
    if bad is not None:
        raise SQLValidationError("Only read-only SELECT queries are allowed.")


def _check_sources(root: exp.Expression, allowed_tables: set[str]) -> None:
    allowed = {t.lower() for t in allowed_tables}
    cte_names = {cte.alias.lower() for cte in root.find_all(exp.CTE)}

    # FROM/JOIN sources must be plain tables or subqueries (blocks UNNEST, table functions, LATERAL).
    for node in root.find_all(exp.From, exp.Join):
        source = node.this
        if isinstance(source, exp.Subquery):
            continue
        if not isinstance(source, exp.Table):
            raise SQLValidationError(FROM_SOURCE_MESSAGE)

    for table in root.find_all(exp.Table):
        # read_csv('x') or 'file.csv' show up as a Table whose `this` is not a plain identifier.
        if not isinstance(table.this, exp.Identifier):
            raise SQLValidationError(FROM_SOURCE_MESSAGE)
        if table.args.get("db") or table.args.get("catalog"):
            raise SQLValidationError(
                "Schema-qualified tables (like main.sales or information_schema.tables) are not "
                "allowed. Use the plain table name."
            )
        if table.name.lower() not in allowed | cte_names:
            raise SQLValidationError(
                f"Unknown table '{table.name}'. Available tables: {sorted(allowed_tables)}."
            )


def _check_functions(root: exp.Expression) -> None:
    for func in root.find_all(exp.Func):
        name = _function_name(func)
        if name in BLOCKED_FUNCTIONS or name.startswith(BLOCKED_FUNCTION_PREFIXES):
            raise SQLValidationError(f"The function '{name}' is not allowed.")


def _force_limit(root: exp.Expression, max_rows: int) -> tuple[exp.Expression, bool]:
    """Keep a literal LIMIT <= max_rows; otherwise add or replace it with max_rows."""
    limit = root.args.get("limit")
    if limit is not None:
        count = limit.args.get("expression")
        if isinstance(count, exp.Literal) and count.is_int and int(count.name) <= max_rows:
            return root, False
    return root.limit(max_rows), True


def validate_sql(
    sql: str, allowed_tables: set[str], max_rows: int | None = None
) -> ValidatedSQL:
    max_rows = max_rows or settings.max_result_rows
    text = (sql or "").strip()
    if not text:
        raise SQLValidationError("The SQL query is empty.")
    if len(text) > MAX_SQL_CHARS:
        raise SQLValidationError(f"The SQL query is too long (max {MAX_SQL_CHARS} characters).")

    try:
        statements = [s for s in sqlglot.parse(text, read=DIALECT) if s is not None]
    except SqlglotError as exc:  # ParseError and TokenError both land here
        raise SQLValidationError(f"SQL syntax error: {str(exc)[:300]}") from exc

    if not statements:
        raise SQLValidationError("No SQL statement found.")
    if len(statements) != 1:
        raise SQLValidationError(
            f"Exactly one SQL statement is allowed, but {len(statements)} were found."
        )

    root = statements[0]
    if not isinstance(root, ROOT_TYPES):
        raise SQLValidationError(
            "Only SELECT queries are allowed (WITH ... SELECT and UNION are fine)."
        )

    _check_forbidden_nodes(root)
    _check_sources(root, allowed_tables)
    _check_functions(root)
    root, limit_applied = _force_limit(root, max_rows)

    # comments=False drops any comments, so they can't hide text or swallow the appended LIMIT.
    return ValidatedSQL(
        sql=root.sql(dialect=DIALECT, comments=False),
        original_sql=text,
        limit_applied=limit_applied,
    )   