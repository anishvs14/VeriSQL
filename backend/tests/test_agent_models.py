import pytest
from pydantic import ValidationError

from app.agent_models import SQLGeneration


def test_unknown_chart_type_falls_back_to_table():
    gen = SQLGeneration.model_validate(
        {"thought_process": "x", "sql_query": "SELECT 1", "chart_type": "donut"}
    )
    assert gen.chart_type == "table"


def test_chart_type_is_case_insensitive_and_defaults_to_table():
    gen = SQLGeneration.model_validate({"sql_query": "SELECT 1", "chart_type": " Bar "})
    assert gen.chart_type == "bar"
    assert SQLGeneration.model_validate({"sql_query": "SELECT 1"}).chart_type == "table"


def test_missing_thought_process_is_ok_but_empty_sql_is_not():
    assert SQLGeneration.model_validate({"sql_query": "SELECT 1"}).thought_process == ""
    with pytest.raises(ValidationError):
        SQLGeneration.model_validate({"thought_process": "x", "sql_query": ""})