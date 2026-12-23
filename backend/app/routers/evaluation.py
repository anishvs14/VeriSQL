"""GET /eval/results -> the latest saved evaluation report (served from eval/eval_results.json)."""
from fastapi import APIRouter, HTTPException

from app.services.eval_runner import EvalReport, load_report

router = APIRouter(prefix="/eval", tags=["eval"])


@router.get("/results", response_model=EvalReport)
def get_eval_results() -> EvalReport:
    report = load_report()
    if report is None:
        raise HTTPException(
            status_code=404,
            detail="No evaluation results yet. Run `python -m scripts.run_eval` in backend/.",
        )
    return report