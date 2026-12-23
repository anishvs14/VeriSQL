import { describe, expect, it } from "vitest";
import { formatCell, formatDuration, formatPercent } from "./format.js";

describe("format helpers", () => {
  it("formats table cells", () => {
    expect(formatCell(null)).toBe("\u2014");
    expect(formatCell(1234567)).toBe("1,234,567");
    expect(formatCell(1234.5678)).toBe("1,234.57");
    expect(formatCell("Books")).toBe("Books");
  });

  it("formats percentages and durations", () => {
    expect(formatPercent(0.9567)).toBe("95.7%");
    expect(formatPercent(null)).toBe("n/a");
    expect(formatDuration(450)).toBe("450 ms");
    expect(formatDuration(2500)).toBe("2.5 s");
  });
});