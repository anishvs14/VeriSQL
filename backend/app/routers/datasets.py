"""Dataset endpoints: list, inspect, upload."""
import uuid
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.models import DatasetProfile, DatasetSummary, UploadResponse
from app.services.dataset_store import DatasetNotFoundError, list_profiles, load_profile
from app.services.identifiers import sanitize_identifier
from app.services.ingestion import IngestionError, ingest_csv

router = APIRouter(prefix="/datasets", tags=["datasets"])

UPLOAD_NOTICE = (
    "Uploaded datasets are temporary: the free hosting disk is wiped on restarts, "
    "so they may disappear. The demo dataset is always rebuilt automatically."
)
CHUNK_SIZE = 1024 * 1024  # read uploads 1 MB at a time


@router.get("", response_model=list[DatasetSummary])
def list_datasets() -> list[DatasetSummary]:
    return [DatasetSummary.from_profile(p) for p in list_profiles()]


@router.get("/{dataset_id}", response_model=DatasetProfile)
def get_dataset(dataset_id: str) -> DatasetProfile:
    try:
        return load_profile(dataset_id)
    except DatasetNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/upload", response_model=UploadResponse, status_code=201)
async def upload_dataset(file: UploadFile = File(...)) -> UploadResponse:
    filename = file.filename or "upload.csv"
    if not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only .csv files are supported.")

    settings.ensure_dirs()
    dataset_id = uuid.uuid4().hex[:12]
    tmp_path: Path = settings.tmp_dir / f"{dataset_id}.csv"
    max_bytes = settings.max_upload_mb * 1024 * 1024
    written = 0

    try:
        # Stream to disk and abort as soon as the size limit is exceeded.
        with tmp_path.open("wb") as out:
            while True:
                chunk = await file.read(CHUNK_SIZE)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"File is larger than the {settings.max_upload_mb} MB limit.",
                    )
                out.write(chunk)

        if written == 0:
            raise HTTPException(status_code=400, detail="The uploaded file is empty.")

        stem = Path(filename).stem
        table_name = sanitize_identifier(stem, fallback="data", digit_prefix="t_")[:40]
        # Ingestion is blocking (DuckDB), so run it off the event loop.
        profile = await run_in_threadpool(
            ingest_csv, tmp_path, dataset_id, stem[:80], table_name, False
        )
    except IngestionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    return UploadResponse(profile=profile, notice=UPLOAD_NOTICE)