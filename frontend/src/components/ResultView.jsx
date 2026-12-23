import { useState } from "react";
import { buildChartSpec } from "../lib/chart.js";
import ResultChart from "./ResultChart.jsx";
import ResultTable from "./ResultTable.jsx";

export default function ResultView({ result, chartType }) {
  const spec = buildChartSpec(chartType, result);
  const hasChart = spec.kind !== "table";
  const [view, setView] = useState(hasChart ? "chart" : "table");

  if (result.row_count === 0) return null;
  return (
    <div className="space-y-2">
      {hasChart && (
        <div className="flex gap-2 text-sm">
          {["chart", "table"].map((name) => (
            <button
              key={name}
              type="button"
              onClick={() => setView(name)}
              className={`rounded-md px-3 py-1 ${
                view === name ? "bg-indigo-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200"
              }`}
            >
              {name === "chart" ? "Chart" : "Table"}
            </button>
          ))}
        </div>
      )}
      {hasChart && view === "chart" ? <ResultChart spec={spec} /> : <ResultTable result={result} />}
      <p className="text-xs text-slate-500">
        {result.row_count} row{result.row_count === 1 ? "" : "s"}
        {result.possibly_truncated ? " (row limit reached, so more rows may exist)" : ""}
      </p>
    </div>
  );
}