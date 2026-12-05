"""CSV -> DuckDB ingestion.

Builds into '<id>.building.duckdb' and renames on success, so a failed upload never leaves
a half-built dataset. The write connection is closed before returning; later parts open the
final file with read_only=True.
"""
import os
from pathlib import Path

import duckdb

from app.config import settings
from app.models import DatasetProfile
from app.services.dataset_store import db_path_for, save_profile
from app.services.identifiers import make_unique, quote_ident, sanitize_identifier
from app.services.profiler import profile_table

# sample_size=-1 scans the whole file for type detection (fine at <=10 MB) so a bad value
# on row 30,000 doesn't break ingestion halfway.
READ_CSV_OPTIONS = "header=true, sample_size=-1"

CSV_HELP = (
    "Could not parse this CSV. Make sure it has a header row and is saved as UTF-8 "
    "(in Excel: Save As -> 'CSV UTF-8')."
)


class IngestionError(Exception):
    """A problem the user can fix (bad CSV, too big). The message is shown to them."""


def _build_table(
    con: duckdb.DuckDBPyConnection,
    read_csv_sql: str,
    dataset_id: str,
    display_name: str,
    table_name: str,
    is_demo: bool,
) -> DatasetProfile:
    # Step 1: ask DuckDB what columns the CSV has (names + sniffed types).
    try:
        described = con.execute(f"DESCRIBE SELECT * FROM {read_csv_sql}").fetchall()
    except duckdb.Error as exc:
        raise IngestionError(f"{CSV_HELP} (details: {str(exc)[:200]})") from exc

    if not described:
        raise IngestionError("The CSV has no columns.")
    if len(described) > settings.max_columns:
        raise IngestionError(
            f"The CSV has {len(described)} columns, but the limit is {settings.max_columns}."
        )

    # Step 2: normalize column names, then create the table with aliases.
    old_names = [row[0] for row in described]
    new_names = make_unique(
        [sanitize_identifier(n, f"col_{i}") for i, n in enumerate(old_names, start=1)]
    )
    select_list = ", ".join(
        f"{quote_ident(old)} AS {quote_ident(new)}" for old, new in zip(old_names, new_names)
    )
    try:
        con.execute(
            f"CREATE TABLE {quote_ident(table_name)} AS SELECT {select_list} FROM {read_csv_sql}"
        )
    except duckdb.Error as exc:
        raise IngestionError(f"{CSV_HELP} (details: {str(exc)[:200]})") from exc

    # Step 3: enforce row limits, then profile.
    row_count = con.execute(f"SELECT COUNT(*) FROM {quote_ident(table_name)}").fetchone()[0]
    if row_count == 0:
        raise IngestionError("The CSV has a header but no data rows.")
    if row_count > settings.max_rows:
        raise IngestionError(
            f"The CSV has {row_count} rows, but the limit is {settings.max_rows}."
        )

    return profile_table(con, dataset_id, display_name, table_name, is_demo)


def ingest_csv(
    csv_path: Path,
    dataset_id: str,
    display_name: str,
    table_name: str,
    is_demo: bool = False,
) -> DatasetProfile:
    settings.ensure_dirs()
    final_path = db_path_for(dataset_id)  # also validates dataset_id
    build_path = settings.datasets_dir / f"{dataset_id}.building.duckdb"
    build_path.unlink(missing_ok=True)

    # The path is server-generated, but escape quotes anyway. as_posix() keeps Windows paths happy.
    csv_literal = csv_path.resolve().as_posix().replace("'", "''")
    read_csv_sql = f"read_csv('{csv_literal}', {READ_CSV_OPTIONS})"

    try:
        con = duckdb.connect(str(build_path))
        try:
            profile = _build_table(
                con, read_csv_sql, dataset_id, display_name, table_name, is_demo
            )
            con.execute("CHECKPOINT")  # flush everything into the main file
        finally:
            con.close()  # must be closed before rename (Windows locks open files)
        os.replace(build_path, final_path)
    except Exception:
        build_path.unlink(missing_ok=True)
        raise

    save_profile(profile)  # written last: dataset_exists() needs both files
    return profile