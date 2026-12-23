"""Token-budgeted schema context for the SQL prompt.

Starts with the richest description and steps down through DETAIL_LEVELS until it fits the
token budget. Table name, every column name + type, the reference date and the term hints are
kept at every level: dropping a column would invite the model to invent one.
"""
import calendar
import json
import math
from dataclasses import dataclass
from datetime import date

from app.models import DatasetProfile
from app.services.matcher import MatchResult
from app.services.prompts import neutralize

DEFAULT_MAX_CONTEXT_TOKENS = 1500


def estimate_tokens(text: str) -> int:
    """Rough token count (about 4 characters per token). No tokenizer dependency on purpose."""
    return math.ceil(len(text) / 4)


@dataclass(frozen=True)
class DetailLevel:
    max_distinct_values: int  # list a column's values only if it has at most this many
    sample_rows: int
    show_nulls: bool
    show_ranges: bool


# From richest to leanest.
DETAIL_LEVELS = (
    DetailLevel(max_distinct_values=20, sample_rows=3, show_nulls=True, show_ranges=True),
    DetailLevel(max_distinct_values=10, sample_rows=2, show_nulls=True, show_ranges=True),
    DetailLevel(max_distinct_values=6, sample_rows=1, show_nulls=False, show_ranges=True),
    DetailLevel(max_distinct_values=0, sample_rows=0, show_nulls=False, show_ranges=True),
    DetailLevel(max_distinct_values=0, sample_rows=0, show_nulls=False, show_ranges=False),
)


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def describe_months(ref: date) -> str:
    """Concrete date ranges for 'last month' / 'this year', resolved from the data's latest date."""
    start, end = _month_bounds(ref.year, ref.month)
    prev_year, prev_month = (ref.year - 1, 12) if ref.month == 1 else (ref.year, ref.month - 1)
    prev_start, prev_end = _month_bounds(prev_year, prev_month)
    return (
        f'Latest month: {start:%Y-%m} ({start} to {end}) = "last month"; '
        f"month before: {prev_start:%Y-%m} ({prev_start} to {prev_end}); "
        f'latest year: {ref.year} = "this year"'
    )


def _render(profile: DatasetProfile, matches: MatchResult | None, level: DetailLevel) -> str:
    lines = [
        "<dataset_context>",
        f"Table: {profile.table_name}  ({profile.row_count} rows)",
        "Columns:",
    ]
    for col in profile.columns:
        details: list[str] = []
        if level.show_ranges and col.min_value is not None and col.max_value is not None:
            details.append(f"range {neutralize(col.min_value)} to {neutralize(col.max_value)}")
        if col.distinct_values is not None and len(col.distinct_values) <= level.max_distinct_values:
            details.append("values: " + ", ".join(neutralize(v) for v in col.distinct_values))
        elif level.max_distinct_values > 0:
            details.append(f"{col.distinct_count} distinct values")
        if level.show_nulls and col.null_count:
            details.append(f"{col.null_count} nulls")
        line = f"- {col.name} ({col.dtype})"
        if details:
            line += ": " + "; ".join(details)
        lines.append(line)

    date_col = next((c for c in profile.columns if c.name == profile.primary_date_column), None)
    if date_col and date_col.min_value and date_col.max_value:
        lines.append("")
        lines.append(f'Reference date (treat as "today"): {date_col.max_value[:10]}')
        lines.append(
            f"Default date column for time questions: {date_col.name} "
            f"(data spans {date_col.min_value[:10]} to {date_col.max_value[:10]})"
        )
        try:
            lines.append(describe_months(date.fromisoformat(date_col.max_value[:10])))
        except ValueError:
            pass  # unparseable max date: skip the month ranges, keep the reference date
        others = [c.name for c in profile.columns if c.kind == "date" and c.name != date_col.name]
        if others:
            lines.append("Other date columns: " + ", ".join(others))

    if matches and (matches.columns or matches.values):
        lines.append("")
        lines.append("Term hints (question words matched to the schema):")
        for cm in matches.columns:
            lines.append(f'- "{neutralize(cm.term)}" -> column {cm.column}')
        for vm in matches.values:
            lines.append(
                f'- "{neutralize(vm.term)}" -> value \'{neutralize(vm.value)}\' in column {vm.column}'
            )

    if level.sample_rows > 0 and profile.sample_rows:
        lines.append("")
        lines.append("Sample rows (JSON):")
        for row in profile.sample_rows[: level.sample_rows]:
            clean = {k: (neutralize(v) if isinstance(v, str) else v) for k, v in row.items()}
            lines.append(json.dumps(clean, ensure_ascii=False))
    lines.append("</dataset_context>")
    return "\n".join(lines)


def build_schema_context(
    profile: DatasetProfile,
    matches: MatchResult | None = None,
    max_tokens: int = DEFAULT_MAX_CONTEXT_TOKENS,
) -> str:
    context = ""
    for level in DETAIL_LEVELS:
        context = _render(profile, matches, level)
        if estimate_tokens(context) <= max_tokens:
            return context
    # Even the leanest level is over budget: still send every column rather than drop one.
    return context