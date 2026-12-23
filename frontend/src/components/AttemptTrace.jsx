import Badge from "./Badge.jsx";
import { formatDuration } from "../lib/format.js";

const STATUS = {
  success: ["Succeeded", "green"],
  validation_error: ["Blocked by guardrails", "amber"],
  execution_error: ["Database error", "red"],
  timeout: ["Timed out", "amber"],
  llm_output_error: ["Invalid model output", "amber"],
};

export default function AttemptTrace({ attempts }) {
  const retried = attempts.length > 1;
  return (
    <details open={retried} className="rounded-lg border border-slate-200 bg-slate-50 p-3">
      <summary className="cursor-pointer text-sm font-medium text-slate-700">
        Attempt trace ({attempts.length} attempt{attempts.length === 1 ? "" : "s"}
        {retried ? ", with retries" : ""})
      </summary>
      <ol className="mt-3 space-y-3">
        {attempts.map((a) => {
          const [label, tone] = STATUS[a.status] ?? [a.status, "slate"];
          return (
            <li key={a.attempt} className="rounded-md border border-slate-200 bg-white p-3 text-sm">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">Attempt {a.attempt}</span>
                <span className="flex items-center gap-2">
                  <span className="text-xs text-slate-500">{formatDuration(a.elapsed_ms)}</span>
                  <Badge tone={tone}>{label}</Badge>
                </span>
              </div>
              {a.thought_process && <p className="mt-2 text-slate-600 italic">{a.thought_process}</p>}
              {a.sql && (
                <pre className="mt-2 overflow-x-auto rounded bg-slate-900 p-2 text-xs text-slate-100">{a.sql}</pre>
              )}
              {a.error && (
                <pre className="mt-2 overflow-x-auto rounded bg-red-50 p-2 text-xs whitespace-pre-wrap text-red-800">
                  {a.error}
                </pre>
              )}
            </li>
          );
        })}
      </ol>
    </details>
  );
}