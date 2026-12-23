import { describe, expect, it } from "vitest";
import { buildChartSpec } from "./chart.js";

const result = (columns, rows) => ({ columns, rows, row_count: rows.length });

describe("buildChartSpec", () => {
  it("builds a bar chart from a category column and a numeric column", () => {
    const spec = buildChartSpec("bar", result(["category", "revenue"], [["Books", 30], ["Games", 70]]));
    expect(spec).toEqual({
      kind: "bar",
      data: [
        { category: "Books", revenue: 30 },
        { category: "Games", revenue: 70 },
      ],
      xKey: "category",
      yKeys: ["revenue"],
    });
  });

  it("uses at most three numeric series", () => {
    const spec = buildChartSpec("line", result(["m", "a", "b", "c", "d"], [["2024-01", 1, 2, 3, 4]]));
    expect(spec.kind).toBe("line");
    expect(spec.yKeys).toEqual(["a", "b", "c"]);
  });

  it("falls back to a bar chart when a pie would have too many slices", () => {
    const rows = Array.from({ length: 9 }, (_, i) => [`c${i}`, i + 1]);
    expect(buildChartSpec("pie", result(["name", "n"], rows)).kind).toBe("bar");
    expect(buildChartSpec("pie", result(["name", "n"], rows.slice(0, 3))).kind).toBe("pie");
  });

  it("builds a scatter chart from the first two numeric columns", () => {
    const spec = buildChartSpec("scatter", result(["label", "x", "y"], [["a", 1, 2], ["b", 3, 4]]));
    expect(spec).toMatchObject({ kind: "scatter", xKey: "x", yKey: "y" });
    expect(buildChartSpec("scatter", result(["label", "x"], [["a", 1]])).kind).toBe("table");
  });

  it("falls back to a table when a chart makes no sense", () => {
    expect(buildChartSpec("bar", result(["a", "b"], [["x", "y"]])).kind).toBe("table"); // no numbers
    expect(buildChartSpec("bar", result(["a"], [[1]])).kind).toBe("table"); // one column
    expect(buildChartSpec("bar", result(["a", "b"], [])).kind).toBe("table"); // no rows
    expect(buildChartSpec("none", result(["a", "b"], [["x", 1]])).kind).toBe("table");
    expect(buildChartSpec("bar", null).kind).toBe("table");
  });

  it("ignores nulls when detecting numeric columns", () => {
    const spec = buildChartSpec("bar", result(["a", "b"], [["x", null], ["y", 5]]));
    expect(spec.kind).toBe("bar");
  });
});