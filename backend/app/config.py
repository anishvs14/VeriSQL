"""Central configuration. Every value can be overridden in backend/.env."""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent  # .../backend
load_dotenv(BASE_DIR / ".env", encoding="utf-8")


def _int_env(name: str, default: int) -> int:
    return int(os.getenv(name, str(default)))


def _float_env(name: str, default: float) -> float:
    return float(os.getenv(name, str(default)))


def _list_env(name: str, default: str) -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


@dataclass
class Settings:
    # Mutable on purpose: tests point data_dir at a temp folder.
    data_dir: Path = field(default_factory=lambda: Path(os.getenv("DATA_DIR") or BASE_DIR / "data"))
    max_upload_mb: int = field(default_factory=lambda: _int_env("MAX_UPLOAD_MB", 10))
    max_rows: int = field(default_factory=lambda: _int_env("MAX_ROWS", 100_000))
    max_columns: int = field(default_factory=lambda: _int_env("MAX_COLUMNS", 50))
    cors_origins: list[str] = field(
        default_factory=lambda: _list_env("CORS_ORIGINS", "http://localhost:5173")
    )

    # --- Query guardrails (Part 2) ---
    query_timeout_seconds: float = field(
        default_factory=lambda: _float_env("QUERY_TIMEOUT_SECONDS", 10.0)
    )
    max_result_rows: int = field(default_factory=lambda: _int_env("MAX_RESULT_ROWS", 200))
    # Render free tier has 512 MB total, so keep DuckDB well below that.
    duckdb_memory_limit: str = field(
        default_factory=lambda: os.getenv("DUCKDB_MEMORY_LIMIT", "256MB")
    )

    # --- LLM (Part 3) ---
    llm_provider: str = field(
        default_factory=lambda: os.getenv("LLM_PROVIDER", "groq").strip().lower()
    )
    groq_api_key: str = field(default_factory=lambda: os.getenv("GROQ_API_KEY", "").strip())
    groq_model: str = field(
        default_factory=lambda: os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile").strip()
    )
    llm_timeout_seconds: float = field(
        default_factory=lambda: _float_env("LLM_TIMEOUT_SECONDS", 30.0)
    )
    # Retries after the first attempt, so the agent makes at most 1 + max_sql_retries attempts.
    max_sql_retries: int = field(default_factory=lambda: _int_env("MAX_SQL_RETRIES", 3))

    @property
    def datasets_dir(self) -> Path:
        return self.data_dir / "datasets"

    @property
    def tmp_dir(self) -> Path:
        return self.data_dir / "tmp"

    def ensure_dirs(self) -> None:
        self.datasets_dir.mkdir(parents=True, exist_ok=True)
        self.tmp_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()