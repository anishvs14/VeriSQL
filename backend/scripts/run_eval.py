"""Run the evaluation harness against the demo dataset. From backend/:

    python -m scripts.run_eval                # full run; resumes from the cache; saves eval/eval_results.json
    python -m scripts.run_eval --fresh        # ignore cached results (do this after changing prompts/code)
    python -m scripts.run_eval --limit 3      # smoke test on the first 3 questions (not saved unless --output)
    python -m scripts.run_eval --delay 4      # seconds to pause between questions (default 2)
"""
import argparse
from pathlib import Path

from app.demo_data import DEMO_DATASET_ID, ensure_demo_dataset
from app.services.eval_runner import (
    RESULTS_PATH,
    EvalAborted,
    EvalReport,
    QuestionResult,
    cache_path,
    load_gold_questions,
    run_eval,
)
from app.services.llm_client import LLMConfigError, get_llm_provider


def _print_progress(done: int, total: int, result: QuestionResult, from_cache: bool) -> None:
    mark = "ok  " if result.correct else "FAIL"
    source = " (cached)" if from_cache else ""
    detail = f" [{result.failure_type}]" if result.failure_type else ""
    print(f"[{done:>2}/{total}] {mark} {result.id} attempts={result.attempts}{detail}{source}")


def _pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.1%}"


def _print_summary(report: EvalReport, saved_to: Path | None) -> None:
    m = report.metrics
    print(f"\n=== Evaluation: {report.model} on {report.dataset_id} ===")
    print(f"Answerable questions : {m.answerable_questions}")
    print(f"First-pass accuracy  : {_pct(m.first_pass_accuracy)}")
    print(f"Post-retry accuracy  : {_pct(m.post_retry_accuracy)}  (recovered by retry: {m.recovered_by_retry})")
    print(f"Average attempts     : {m.avg_attempts}")
    print(f"Clarification cases  : {m.clarification_questions}  accuracy {_pct(m.clarification_accuracy)}")
    print(f"Failure types        : {m.failure_types or 'none'}")
    print(f"Accuracy by tag      : {m.accuracy_by_tag}")
    print(f"Saved to             : {saved_to if saved_to else 'not saved (partial run)'}")


def main(argv: list[str] | None = None, provider=None) -> int:
    parser = argparse.ArgumentParser(description="Run the text-to-SQL evaluation harness.")
    parser.add_argument("--fresh", action="store_true", help="ignore cached results")
    parser.add_argument("--limit", type=int, default=None, help="only run the first N questions")
    parser.add_argument("--delay", type=float, default=2.0, help="seconds between questions")
    parser.add_argument("--output", default=None, help="where to save the report JSON")
    args = parser.parse_args(argv)

    ensure_demo_dataset()
    questions = load_gold_questions()
    if args.limit:
        questions = questions[: args.limit]

    if provider is None:
        try:
            provider = get_llm_provider()
        except LLMConfigError as exc:
            print(f"Cannot run the evaluation: {exc}")
            return 2

    output = Path(args.output) if args.output else (None if args.limit else RESULTS_PATH)
    print(f"Running {len(questions)} questions (cache: {cache_path()})")
    try:
        report = run_eval(
            DEMO_DATASET_ID,
            provider,
            questions=questions,
            results_file=output,
            delay_seconds=args.delay,
            use_cache=not args.fresh,
            on_progress=_print_progress,
        )
    except EvalAborted as exc:
        print(f"\nStopped: {exc}\nProgress is cached; rerun the same command to resume.")
        return 1

    _print_summary(report, output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())