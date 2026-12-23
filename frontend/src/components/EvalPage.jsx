import { useEffect, useState } from "react";
import { ApiError, describeError, getEvalResults } from "../lib/api.js";
import { formatPercent } from "../lib/format.js";
import Badge from "./Badge.jsx";

const OUTCOME = {
  correct: ["Correct", "green"],
  clarification_ok: ["Asked to clarify", "green"],
  wrong_result: ["Wrong result", "red"],
  gave_up: ["Gave up", "red"],
  clarification_missing: ["Should have asked", "red"],
  unexpected_clarification: ["Asked needlessly", "amber"],
};

function Metric({ label, value, hint }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      <p className="text-xs tracking-wide text-slate-500 uppercase">{label}</p>
      <p className="mt-1 text-2xl font-semibold">{value}</p>
      {hint && <p className="mt-1 text-xs text-slate-500">{hint}</p>}
    </div>
  );
}

export default function EvalPage() {
  const [state, setState] = useState({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    getEvalResults()
      .then((report) => !cancelled && setState({ status: "ready", report }))
      .catch((err) => {
        if (cancelled) return;
        const missing = err instanceof ApiError && err.status === 404;
        setState({ status: missing ? "missing" : "error", message: describeError(err) });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (state.status === "loading") return <p className="text-slate-600">Loading evaluation results...</p>;
  if (state.status === "missing") {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 p-6 text-sm text-slate-700">
        <p className="font-medium">No evaluation results yet.</p>
        <p className="mt-1">
          Run <code className="rounded bg-slate-100 px-1">python -m scripts.run_eval</code> in the backend folder and
          commit <code className="rounded bg-slate-100 px-1">backend/eval/eval_results.json</code>.
        </p>
      </div>
    );
  }
  if (state.status === "error") {
    return <div role="alert" className="rounded-xl bg-red-50 p-4 text-sm text-red-800">{state.message}</div>;
  }

  const { report } = state;
  const m = report.metrics;
  const failures = Object.entries(m.failure_types);
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold">Evaluation results</h2>
        <p className="text-sm text-slate-600">
          {report.model} on {report.dataset_id}, {m.total_questions} questions, generated {report.generated_at}
        </p>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Metric label="First-pass accuracy" value={formatPercent(m.first_pass_accuracy)} hint="correct on attempt 1" />
        <Metric label="Post-retry accuracy" value={formatPercent(m.post_retry_accuracy)} hint="correct after retries" />
        <Metric label="Recovered by retry" value={m.recovered_by_retry} hint="fixed its own error" />
        <Metric label="Avg attempts" value={m.avg_attempts ?? "n/a"} hint="per answerable question" />
        <Metric label="Clarification accuracy" value={formatPercent(m.clarification_accuracy)} hint={`${m.clarification_questions} cases`} />
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="mb-2 font-medium">Failure types</h3>
          {failures.length === 0 ? (
            <p className="text-sm text-slate-600">None. Every question passed.</p>
          ) : (
            <ul className="space-y-1 text-sm">
              {failures.map(([name, count]) => (
                <li key={name} className="flex justify-between">
                  <span>{name}</span>
                  <span className="font-medium">{count}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
        <section className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <h3 className="mb-2 font-medium">Accuracy by tag</h3>
          <ul className="space-y-2 text-sm">
            {Object.entries(m.accuracy_by_tag).map(([tag, value]) => (
              <li key={tag}>
                <div className="flex justify-between">
                  <span>{tag}</span>
                  <span>{formatPercent(value)}</span>
                </div>
                <div className="h-1.5 rounded bg-slate-100">
                  <div className="h-1.5 rounded bg-indigo-500" style={{ width: `${Math.round(value * 100)}%` }} />
                </div>
              </li>
            ))}
          </ul>
        </section>
      </div>

      <section className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
        <table className="min-w-full text-left text-sm">
          <thead className="bg-slate-100 text-slate-700">
            <tr>
              <th className="px-3 py-2">ID</th>
              <th className="px-3 py-2">Question</th>
              <th className="px-3 py-2">Outcome</th>
              <th className="px-3 py-2 text-right">Attempts</th>
            </tr>
          </thead>
          <tbody>
            {report.results.map((r) => {
              const [label, tone] = OUTCOME[r.outcome] ?? [r.outcome, "slate"];
              return (
                <tr key={r.id} className="border-t border-slate-100 align-top">
                  <td className="px-3 py-2 font-mono text-xs">{r.id}</td>
                  <td className="px-3 py-2">
                    {r.question}
                    {r.sql && (
                      <details className="mt-1">
                        <summary className="cursor-pointer text-xs text-indigo-600">SQL</summary>
                        <pre className="mt-1 overflow-x-auto rounded bg-slate-900 p-2 text-xs text-slate-100">{r.sql}</pre>
                      </details>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <Badge tone={tone}>{label}</Badge>
                  </td>
                  <td className="px-3 py-2 text-right">{r.attempts}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </div>
  );
}