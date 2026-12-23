import { useState } from "react";
import AttemptTrace from "./AttemptTrace.jsx";
import Badge from "./Badge.jsx";
import ResultView from "./ResultView.jsx";

function CopyButton({ text }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard blocked (e.g. insecure context): nothing useful to do
    }
  }
  return (
    <button type="button" onClick={copy} className="text-xs text-indigo-600 hover:underline">
      {copied ? "Copied" : "Copy SQL"}
    </button>
  );
}

function statusBadge(response) {
  if (response.status === "needs_clarification") return <Badge tone="indigo">Needs clarification</Badge>;
  if (response.status === "failed") return <Badge tone="red">Could not answer</Badge>;
  const retries = response.attempts.length - 1;
  return retries > 0 ? (
    <Badge tone="amber">{`Answered after ${retries} self-correction${retries === 1 ? "" : "s"}`}</Badge>
  ) : (
    <Badge tone="green">Answered</Badge>
  );
}

export default function AssistantMessage({ response, onClarify, disabled }) {
  const success = response.status === "success";
  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
      {statusBadge(response)}
      <p className="whitespace-pre-wrap">{response.answer}</p>

      {response.status === "needs_clarification" && (
        <div className="flex flex-wrap gap-2">
          {response.clarification_options.map((option) => (
            <button
              key={option}
              type="button"
              disabled={disabled}
              onClick={() => onClarify(option)}
              className="rounded-lg border border-indigo-300 bg-indigo-50 px-3 py-1.5 text-sm font-medium text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
            >
              {option}
            </button>
          ))}
        </div>
      )}

      {success && response.result && <ResultView result={response.result} chartType={response.chart_type} />}

      {response.sql && (
        <details className="rounded-lg border border-slate-200 p-3">
          <summary className="cursor-pointer text-sm font-medium text-slate-700">SQL used</summary>
          <pre className="mt-2 overflow-x-auto rounded bg-slate-900 p-3 text-xs text-slate-100">{response.sql}</pre>
          <div className="mt-2">
            <CopyButton text={response.sql} />
          </div>
        </details>
      )}

      {response.attempts.length > 0 && <AttemptTrace attempts={response.attempts} />}
    </div>
  );
}