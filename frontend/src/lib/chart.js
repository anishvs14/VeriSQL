// Decides how to draw a query result. The backend suggests a chart_type (already sanity-checked),
// but the browser double-checks it against the actual columns and falls back to a table.
const MAX_PIE_SLICES = 8;
const MAX_SERIES = 3;
const CHARTS = ["bar", "line", "pie", "scatter"];

export function rowsToObjects(columns, rows) {
  return rows.map((row) => Object.fromEntries(columns.map((name, i) => [name, row[i]])));
}

function isNumericColumn(rows, index) {
  const values = rows.map((r) => r[index]).filter((v) => v !== null && v !== undefined);
  return values.length > 0 && values.every((v) => typeof v === "number");
}

export function buildChartSpec(chartType, result) {
  const table = { kind: "table" };
  if (!result || result.row_count === 0) return table;
  const { columns, rows } = result;
  if (!CHARTS.includes(chartType) || columns.length < 2) return table;

  const numeric = columns.map((_, i) => isNumericColumn(rows, i));
  const data = rowsToObjects(columns, rows);

  if (chartType === "scatter") {
    const numericIndexes = numeric.flatMap((isNum, i) => (isNum ? [i] : []));
    if (numericIndexes.length < 2) return table;
    return { kind: "scatter", data, xKey: columns[numericIndexes[0]], yKey: columns[numericIndexes[1]] };
  }

  // Bar / line / pie: first column is the category (or x axis), numeric columns after it are values.
  const yKeys = columns.filter((_, i) => i > 0 && numeric[i]).slice(0, MAX_SERIES);
  if (yKeys.length === 0) return table;
  if (chartType === "pie") {
    if (rows.length > MAX_PIE_SLICES) return { kind: "bar", data, xKey: columns[0], yKeys: yKeys.slice(0, 1) };
    return { kind: "pie", data, nameKey: columns[0], valueKey: yKeys[0] };
  }
  return { kind: chartType, data, xKey: columns[0], yKeys };
}