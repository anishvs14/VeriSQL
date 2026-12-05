"""Where datasets live on disk: <id>.duckdb (data) + <id>.json (saved profile)."""
import re

from app.config import settings
from app.models import DatasetProfile

# Lowercase letters, digits, underscore only: blocks path traversal like "../secret".
DATASET_ID_PATTERN = re.compile(r"^[a-z0-9_]{1,40}$")


class DatasetNotFoundError(Exception):
    pass


def validate_dataset_id(dataset_id: str) -> str:
    if not DATASET_ID_PATTERN.fullmatch(dataset_id):
        raise DatasetNotFoundError(f"Dataset not found: {dataset_id!r}")
    return dataset_id


def db_path_for(dataset_id: str):
    return settings.datasets_dir / f"{validate_dataset_id(dataset_id)}.duckdb"


def profile_path_for(dataset_id: str):
    return settings.datasets_dir / f"{validate_dataset_id(dataset_id)}.json"


def dataset_exists(dataset_id: str) -> bool:
    try:
        return db_path_for(dataset_id).exists() and profile_path_for(dataset_id).exists()
    except DatasetNotFoundError:
        return False


def save_profile(profile: DatasetProfile) -> None:
    profile_path_for(profile.dataset_id).write_text(
        profile.model_dump_json(indent=2), encoding="utf-8"
    )


def load_profile(dataset_id: str) -> DatasetProfile:
    if not dataset_exists(dataset_id):
        raise DatasetNotFoundError(f"Dataset not found: {dataset_id!r}")
    text = profile_path_for(dataset_id).read_text(encoding="utf-8")
    return DatasetProfile.model_validate_json(text)


def list_profiles() -> list[DatasetProfile]:
    profiles: list[DatasetProfile] = []
    for path in sorted(settings.datasets_dir.glob("*.json")):
        try:
            profiles.append(load_profile(path.stem))
        except (DatasetNotFoundError, ValueError):
            continue  # skip anything unreadable instead of failing the whole listing
    # Demo first, then newest uploads first.
    profiles.sort(key=lambda p: p.created_at, reverse=True)
    profiles.sort(key=lambda p: not p.is_demo)
    return profiles


def cleanup_stale_files() -> None:
    """Remove leftovers from crashed uploads (called at startup)."""
    for path in settings.datasets_dir.glob("*.building.duckdb*"):
        path.unlink(missing_ok=True)
    for path in settings.tmp_dir.glob("*"):
        if path.is_file():
            path.unlink(missing_ok=True)