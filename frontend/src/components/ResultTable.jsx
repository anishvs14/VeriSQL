import { formatCell } from "../lib/format.js";

export default function ResultTable({ result }) {
  return (
    <div className="max-h-80 overflow-auto rounded-lg border border-slate-200">
      <table className="min-w-full text-left text-sm">
        <thead className="sticky top-0 bg-slate-100 text-slate-700">
          <tr>
            {result.columns.map((name) => (
              <th key={name} className="px-3 py-2 font-medium">
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {result.rows.map((row, r) => (
            <tr key={r} className="border-t border-slate-100">
              {row.map((cell, c) => (
                <td key={c} className={`px-3 py-1.5 ${typeof cell === "number" ? "text-right tabular-nums" : ""}`}>
                  {formatCell(cell)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}