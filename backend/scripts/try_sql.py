"""Manual smoke test for the guardrails. Run from backend/:  python -m scripts.try_sql"""
from app.demo_data import DEMO_DATASET_ID, ensure_demo_dataset
from app.services.sql_executor import SQLExecutionError, SQLTimeoutError, run_safe_query
from app.services.sql_validator import SQLValidationError

# (label, sql, timeout override in seconds or None)
CASES = [
    ("valid aggregate", "SELECT category, COUNT(*) AS orders FROM sales GROUP BY category ORDER BY 1", None),
    ("no LIMIT -> forced", "SELECT order_id, total_revenue FROM sales ORDER BY total_revenue DESC", None),
    ("two statements", "SELECT 1; DROP TABLE sales", None),
    ("DROP", "DROP TABLE sales", None),
    ("file read", "SELECT * FROM read_csv('C:/Windows/win.ini')", None),
    ("wrong column", "SELECT revenue FROM sales", None),
    ("slow query", "SELECT SUM(a.order_id + b.order_id + c.order_id) FROM sales a, sales b, sales c", 1.0),
]


def main() -> None:
    ensure_demo_dataset()
    for label, sql, timeout in CASES:
        print(f"\n== {label}")
        try:
            result = run_safe_query(DEMO_DATASET_ID, sql, timeout_s=timeout)
        except SQLValidationError as exc:
            print(f"BLOCKED: {exc}")
        except SQLTimeoutError as exc:  # must come before SQLExecutionError (its parent class)
            print(f"TIMEOUT: {exc}")
        except SQLExecutionError as exc:
            print(f"DB ERROR: {str(exc).splitlines()[0]}")
        else:
            print(
                f"OK  columns={result.columns}  rows={result.row_count}  "
                f"truncated={result.possibly_truncated}  {result.elapsed_ms} ms"
            )
            print(f"    SQL run: {result.executed_sql}")
            for row in result.rows[:3]:
                print(f"    {row}")


if __name__ == "__main__":
    main()