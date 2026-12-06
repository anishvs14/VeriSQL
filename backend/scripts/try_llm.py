"""One-shot check of schema context + LLM + guardrails (no retries yet; Part 3b adds them).

Run from backend/:
    python -m scripts.try_llm
    python -m scripts.try_llm "Total revenue by region?"
"""
import sys

from app.agent_models import SQLGeneration
from app.demo_data import DEMO_DATASET_ID, ensure_demo_dataset
from app.services.dataset_store import load_profile
from app.services.llm_client import LLMConfigError, LLMError, get_llm_provider
from app.services.prompts import SQL_SYSTEM_PROMPT, build_basic_schema_context, build_sql_user_prompt
from app.services.sql_executor import run_safe_query
from app.services.sql_validator import SQLGuardrailError

DEFAULT_QUESTION = "Which category had the biggest revenue drop last month?"


def main() -> None:
    question = " ".join(sys.argv[1:]) or DEFAULT_QUESTION
    ensure_demo_dataset()
    context = build_basic_schema_context(load_profile(DEMO_DATASET_ID))

    print("=== What the LLM sees (schema context) ===")
    print(context)

    try:
        provider = get_llm_provider()
    except LLMConfigError as exc:
        print(f"\nSkipping the LLM call: {exc}")
        return

    messages = [
        {"role": "system", "content": SQL_SYSTEM_PROMPT},
        {"role": "user", "content": build_sql_user_prompt(context, question, [])},
    ]
    try:
        raw = provider.complete(messages, json_mode=True, max_tokens=800)
    except LLMError as exc:
        print(f"\nLLM call failed: {exc}")
        return
    print("\n=== Raw LLM reply ===")
    print(raw)

    try:
        generation = SQLGeneration.model_validate_json(raw)
    except ValueError as exc:  # pydantic's ValidationError is a ValueError
        print(f"\nReply did not match the expected JSON shape:\n{exc}")
        return
    print("\n=== Parsed ===")
    print(f"thought_process: {generation.thought_process}")
    print(f"chart_type:      {generation.chart_type}")
    print(f"sql_query:       {generation.sql_query}")

    try:
        result = run_safe_query(DEMO_DATASET_ID, generation.sql_query)
    except SQLGuardrailError as exc:
        print(f"\nSQL failed (Part 3b retries this automatically):\n{exc}")
        return
    print(f"\n=== Result ({result.row_count} rows, {result.elapsed_ms} ms) ===")
    print(result.columns)
    for row in result.rows[:10]:
        print(row)


if __name__ == "__main__":
    main()