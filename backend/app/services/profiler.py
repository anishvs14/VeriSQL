"""Profiles a DuckDB table: types, nulls, cardinality, min/max, distinct values, sample rows.

The result is saved as JSON at ingest time so later parts (prompt builder, fuzzy matcher)
never need to rescan the data.
"""
import math
from datetime import date, datetime, timezone
from typing import Any

import duckdb

from app.models import ColumnProfile, DatasetProfile
from app.services.identifiers import quote_ident

LOW_CARDINALITY_MAX = 20  # list distinct values only up to this many
SAMPLE_ROWS = 3
MAX_TEXT_LEN = 60  # truncate cell text: keeps prompts small and limits injection surface

NUMERIC_TYPES = {
    "TINYINT", "SMALLINT", "INTEGER", "BIGINT", "HUGEINT",
    "UTINYINT", "USMALLINT", "UINTEGER", "UBIGINT", "UHUGEINT",
    "FLOAT", "DOUBLE",
}


def classify_dtype(dtype: str) -> str:
    upper = dtype.upper()
    if upper in NUMERIC_TYPES or upper.startswith("DECIMAL"):
        return "numeric"
    if upper == "DATE" or upper.startswith("TIMESTAMP"):
        return "date"
    if upper == "BOOLEAN":
        return "boolean"
    if upper == "VARCHAR":
        return "text"
    return "other"


def _jsonable(value: Any) -> Any:
    """Make a cell value JSON-safe and short."""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return None if (math.isnan(value) or math.isinf(value)) else value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)[:MAX_TEXT_LEN]


def _profile_column(
    con: duckdb.DuckDBPyConnection, qt: str, name: str, dtype: str
) -> ColumnProfile:
    qc = quote_ident(name)
    kind = classify_dtype(dtype)
    min_value: str | None = None
    max_value: str | None = None

    if kind in ("numeric", "date"):
        nulls, distinct, min_value, max_value = con.execute(
            f"SELECT COUNT(*) - COUNT({qc}), COUNT(DISTINCT {qc}), "
            f"CAST(MIN({qc}) AS VARCHAR), CAST(MAX({qc}) AS VARCHAR) FROM {qt}"
        ).fetchone()
    else:
        nulls, distinct = con.execute(
            f"SELECT COUNT(*) - COUNT({qc}), COUNT(DISTINCT {qc}) FROM {qt}"
        ).fetchone()

    distinct_values: list[str] | None = None
    if kind in ("numeric", "text", "boolean") and 0 < distinct <= LOW_CARDINALITY_MAX:
        rows = con.execute(
            f"SELECT DISTINCT {qc} FROM {qt} WHERE {qc} IS NOT NULL "
            f"ORDER BY {qc} LIMIT {LOW_CARDINALITY_MAX}"
        ).fetchall()
        distinct_values = [str(r[0])[:MAX_TEXT_LEN] for r in rows]

    return ColumnProfile(
        name=name,
        dtype=dtype,
        kind=kind,
        null_count=nulls,
        distinct_count=distinct,
        min_value=min_value,
        max_value=max_value,
        distinct_values=distinct_values,
    )


def profile_table(
    con: duckdb.DuckDBPyConnection,
    dataset_id: str,
    display_name: str,
    table_name: str,
    is_demo: bool,
) -> DatasetProfile:
    qt = quote_ident(table_name)
    row_count = con.execute(f"SELECT COUNT(*) FROM {qt}").fetchone()[0]

    described = con.execute(f"DESCRIBE {qt}").fetchall()  # (column_name, column_type, ...)
    columns = [_profile_column(con, qt, row[0], row[1]) for row in described]

    cursor = con.execute(f"SELECT * FROM {qt} LIMIT {SAMPLE_ROWS}")
    names = [d[0] for d in cursor.description]
    sample_rows = [
        {n: _jsonable(v) for n, v in zip(names, row)} for row in cursor.fetchall()
    ]

    primary_date = next((c.name for c in columns if c.kind == "date"), None)

    return DatasetProfile(
        dataset_id=dataset_id,
        display_name=display_name,
        table_name=table_name,
        is_demo=is_demo,
        created_at=datetime.now(timezone.utc),
        row_count=row_count,
        primary_date_column=primary_date,
        columns=columns,
        sample_rows=sample_rows,
    )