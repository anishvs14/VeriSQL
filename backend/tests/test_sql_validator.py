import pytest

from app.services.sql_validator import SQLValidationError, validate_sql

ALLOWED = {"orders"}


def check(sql: str, max_rows: int = 200):
    return validate_sql(sql, ALLOWED, max_rows=max_rows)


def test_simple_select_gets_limit():
    v = check("SELECT category, SUM(revenue) FROM orders GROUP BY category")
    assert v.sql.endswith("LIMIT 200")
    assert v.limit_applied is True


def test_trailing_semicolon_is_fine():
    assert check("SELECT 1 FROM orders;").sql.endswith("LIMIT 200")


def test_small_limit_is_kept():
    v = check("SELECT * FROM orders LIMIT 5")
    assert v.sql.endswith("LIMIT 5")
    assert v.limit_applied is False


def test_large_limit_is_capped():
    v = check("SELECT * FROM orders LIMIT 100000")
    assert v.sql.endswith("LIMIT 200")
    assert "100000" not in v.sql
    assert v.limit_applied is True


def test_cte_allowed():
    v = check(
        "WITH t AS (SELECT category, SUM(revenue) AS r FROM orders GROUP BY category) "
        "SELECT * FROM t ORDER BY r DESC"
    )
    assert v.sql.endswith("LIMIT 200")


def test_subquery_and_union_allowed():
    check(
        "SELECT * FROM (SELECT * FROM orders) AS t "
        "WHERE revenue > (SELECT AVG(revenue) FROM orders)"
    )
    v = check("SELECT category FROM orders UNION ALL SELECT category FROM orders")
    assert v.sql.endswith("LIMIT 200")


def test_table_names_are_case_insensitive():
    check("SELECT * FROM ORDERS")


def test_comments_are_stripped():
    v = check("SELECT * FROM orders -- ; DROP TABLE orders")
    assert "DROP" not in v.sql
    assert v.sql.endswith("LIMIT 200")  # the comment can't swallow the appended LIMIT


BLOCKED = [
    "",
    "   ",
    "SELECT 1; SELECT 2",
    "SELECT * FROM orders; DROP TABLE orders",
    "DROP TABLE orders",
    "DELETE FROM orders",
    "INSERT INTO orders VALUES (1, '2024-01-01', 'x', 1.0)",
    "UPDATE orders SET revenue = 0",
    "CREATE TABLE copy AS SELECT * FROM orders",
    "ATTACH 'other.duckdb' AS other",
    "COPY orders TO 'out.csv'",
    "PRAGMA database_list",
    "INSTALL httpfs",
    "SET memory_limit = '10GB'",
    "SELECT * FROM read_csv('secret.csv')",
    "SELECT * FROM 'secret.csv'",
    "SELECT * FROM orders, read_csv('secret.csv')",
    "SELECT * FROM generate_series(1, 1000000000)",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM main.orders",
    "SELECT * FROM other_table",
    "SELECT read_text('secret.txt')",
    "SELECT current_setting('threads')",
    "SELECT * FROM orders WHERE category IN (SELECT category FROM read_parquet('x.parquet'))",
    "SELECT 'unterminated FROM orders",
]


@pytest.mark.parametrize("sql", BLOCKED)
def test_blocked_queries(sql):
    with pytest.raises(SQLValidationError):
        check(sql)


def test_unknown_table_message_lists_available_tables():
    with pytest.raises(SQLValidationError, match="orders"):
        check("SELECT * FROM other_table")