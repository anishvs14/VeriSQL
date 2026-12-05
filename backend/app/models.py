"""Pydantic models shared by the API, profiler and (later) the agent."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel

ColumnKind = Literal["numeric", "date", "text", "boolean", "other"]


class ColumnProfile(BaseModel):
    name: str
    dtype: str  # DuckDB type string, e.g. BIGINT, DOUBLE, DATE, VARCHAR
    kind: ColumnKind
    null_count: int
    distinct_count: int
    min_value: str | None = None  # only for numeric/date columns
    max_value: str | None = None
    distinct_values: list[str] | None = None  # only for low-cardinality columns


class DatasetProfile(BaseModel):
    dataset_id: str
    display_name: str
    table_name: str
    is_demo: bool
    created_at: datetime
    row_count: int
    primary_date_column: str | None = None  # first date column; "last month" is relative to its max
    columns: list[ColumnProfile]
    sample_rows: list[dict[str, Any]]


class DatasetSummary(BaseModel):
    dataset_id: str
    display_name: str
    table_name: str
    is_demo: bool
    row_count: int
    column_count: int
    created_at: datetime

    @classmethod
    def from_profile(cls, profile: DatasetProfile) -> "DatasetSummary":
        return cls(
            dataset_id=profile.dataset_id,
            display_name=profile.display_name,
            table_name=profile.table_name,
            is_demo=profile.is_demo,
            row_count=profile.row_count,
            column_count=len(profile.columns),
            created_at=profile.created_at,
        )


class UploadResponse(BaseModel):
    profile: DatasetProfile
    notice: str