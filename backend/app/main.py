"""FastAPI entrypoint. Run from backend/: uvicorn app.main:app --reload"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.demo_data import DEMO_DATASET_ID, ensure_demo_dataset
from app.routers import datasets
from app.services.dataset_store import cleanup_stale_files, dataset_exists


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    cleanup_stale_files()
    ensure_demo_dataset()  # rebuilt on every fresh start if missing
    yield


app = FastAPI(title="Text-to-SQL Data Copilot", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(datasets.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "demo_dataset_ready": dataset_exists(DEMO_DATASET_ID)}