import json

import app.services.eval_runner as eval_runner
from app.config import settings
from scripts.run_eval import main as run_eval_main


def test_eval_results_404_when_nothing_saved(client, tmp_path, monkeypatch):
    monkeypatch.setattr(eval_runner, "RESULTS_PATH", tmp_path / "missing.json")
    resp = client.get("/eval/results")
    assert resp.status_code == 404
    assert "run_eval" in resp.json()["detail"]


def test_eval_results_served_after_a_cli_run(client, tmp_path, monkeypatch, make_llm, gen_reply):
    saved = tmp_path / "results.json"
    monkeypatch.setattr(eval_runner, "RESULTS_PATH", saved)
    llm = make_llm([gen_reply("SELECT COUNT(*) AS order_count FROM sales"), "There are 5958 orders."])

    exit_code = run_eval_main(["--limit", "1", "--delay", "0", "--output", str(saved)], provider=llm)
    assert exit_code == 0

    body = client.get("/eval/results").json()
    assert body["dataset_id"] == "demo_sales"
    assert body["metrics"]["total_questions"] == 1
    assert body["metrics"]["post_retry_accuracy"] == 1.0
    assert body["results"][0]["id"] == "q01"


def test_cli_without_api_key_exits_with_code_2(client, monkeypatch, capsys):
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "")
    assert run_eval_main(["--limit", "1"]) == 2
    assert "GROQ_API_KEY" in capsys.readouterr().out


def test_cli_does_not_save_partial_runs_by_default(client, tmp_path, monkeypatch, make_llm, gen_reply):
    monkeypatch.setattr(eval_runner, "RESULTS_PATH", tmp_path / "should_not_exist.json")
    llm = make_llm([gen_reply("SELECT COUNT(*) AS order_count FROM sales"), "ok"])
    assert run_eval_main(["--limit", "1", "--delay", "0"], provider=llm) == 0
    assert not (tmp_path / "should_not_exist.json").exists()