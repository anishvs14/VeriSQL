import time

import duckdb
import pytest

from app.services.dataset_store import DatasetNotFoundError
from app.services.sql_executor import (
    SQLExecutionError,
    SQLTimeoutError,
    open_readonly_connection,
    run_safe_query,
)
from app.services.sql_validator import SQLValidationError


def test_runs_valid_query(tiny_dataset):
    result = run_safe_query(
        tiny_dataset,
        "SELECT category, SUM(revenue) AS total FROM orders GROUP BY category ORDER BY category",
    )
    assert result.columns == ["category", "total"]
    assert result.rows == [["Books", 30.0], ["Games", 70.0], ["Toys", 50.0]]
    assert result.row_count == 3
    assert result.possibly_truncated is False
    assert result.executed_sql.endswith("LIMIT 200")


def test_dates_become_iso_strings(tiny_dataset):
    result = run_safe_query(tiny_dataset, "SELECT MIN(order_date) AS first_day FROM orders")
    assert result.rows == [["2024-01-05"]]


def test_row_limit_is_enforced(tiny_dataset):
    result = run_safe_query(tiny_dataset, "SELECT * FROM orders", max_rows=2)
    assert result.row_count == 2
    assert result.possibly_truncated is True
    assert result.executed_sql.endswith("LIMIT 2")


def test_runtime_error_is_reported_with_duckdb_message(tiny_dataset):
    with pytest.raises(SQLExecutionError, match="nonexistent"):
        run_safe_query(tiny_dataset, "SELECT nonexistent FROM orders")


def test_validation_blocks_before_execution(tiny_dataset):
    with pytest.raises(SQLValidationError):
        run_safe_query(tiny_dataset, "DROP TABLE orders")
    # The table must still be there.
    assert run_safe_query(tiny_dataset, "SELECT COUNT(*) FROM orders").rows == [[5]]


def test_unknown_dataset(tiny_dataset):
    with pytest.raises(DatasetNotFoundError):
        run_safe_query("does_not_exist", "SELECT 1")


def test_connection_is_read_only_and_locked(tiny_dataset, tmp_path):
    # Engine-level defense, independent of the validator: talk to DuckDB directly.
    secret = tmp_path / "secret.csv"
    secret.write_text("a\n1\n", encoding="utf-8", newline="\n")
    con = open_readonly_connection(tiny_dataset)
    try:
        with pytest.raises(duckdb.Error):
            con.execute("CREATE TABLE hacked (i INTEGER)")  # read-only database
        with pytest.raises(duckdb.Error):
            con.execute(f"SELECT * FROM read_csv('{secret.as_posix()}')")  # no external access
        with pytest.raises(duckdb.Error):
            con.execute("SET enable_external_access = true")  # configuration is locked
    finally:
        con.close()


def test_timeout_cancels_slow_query(tiny_dataset):
    # 5^14 (about 6 billion) joined rows: far too slow, so the timer must cancel it.
    aliases = [f"t{i}" for i in range(14)]
    sql = (
        "SELECT SUM(" + " + ".join(f"{a}.order_id" for a in aliases) + ") FROM "
        + ", ".join(f"orders {a}" for a in aliases)
    )
    started = time.perf_counter()
    with pytest.raises(SQLTimeoutError):
        run_safe_query(tiny_dataset, sql, timeout_s=0.5)
    assert time.perf_counter() - started < 10