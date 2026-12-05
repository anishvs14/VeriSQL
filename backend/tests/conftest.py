import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services.ingestion import ingest_csv

TINY_CSV = (
    "order_id,order_date,category,revenue\n"
    "1,2024-01-05,Books,10.0\n"
    "2,2024-01-06,Books,20.0\n"
    "3,2024-02-01,Games,30.0\n"
    "4,2024-02-02,Games,40.0\n"
    "5,2024-02-03,Toys,50.0\n"
)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    # Each test gets its own empty data dir; the lifespan rebuilds the demo dataset inside it.
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    with TestClient(app) as test_client:  # `with` is required so startup/lifespan runs
        yield test_client


@pytest.fixture()
def tiny_dataset(tmp_path, monkeypatch) -> str:
    """A 5-row dataset (table name: orders) with known values. Returns its dataset_id."""
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    csv_path = tmp_path / "tiny.csv"
    csv_path.write_text(TINY_CSV, encoding="utf-8", newline="\n")
    ingest_csv(csv_path, dataset_id="tiny", display_name="Tiny", table_name="orders")
    return "tiny"