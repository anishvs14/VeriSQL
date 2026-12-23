"""FastAPI entrypoint. Run from backend/: uvicorn app.main:app --reload"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.demo_data import DEMO_DATASET_ID, ensure_demo_dataset
from app.routers import ask, datasets, evaluation
from app.services.dataset_store import cleanup_stale_files, dataset_exists

# Makes the agent's per-attempt log lines visible in the uvicorn console.
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.ensure_dirs()
    cleanup_stale_files()
    ensure_demo_dataset()  # rebuilt on every fresh start if missing
    yield


app = FastAPI(title="Text-to-SQL Data Copilot", version="0.5.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],  # lets the browser read it on 429 responses
)

app.include_router(datasets.router)
app.include_router(ask.router)
app.include_router(evaluation.router)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "demo_dataset_ready": dataset_exists(DEMO_DATASET_ID)}