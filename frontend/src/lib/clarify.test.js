import { describe, expect, it } from "vitest";
import { applyClarification } from "./clarify.js";

describe("applyClarification", () => {
  it("replaces the ambiguous word, ignoring case", () => {
    expect(applyClarification("Show revenue by Date", "date", "order_date")).toBe("Show revenue by order_date");
  });

  it("only replaces whole words", () => {
    expect(applyClarification("Update the date column", "date", "order_date")).toBe("Update the order_date column");
  });

  it("supports value options such as 'region West'", () => {
    expect(applyClarification("sales in the west", "west", "region West")).toBe("sales in the region West");
  });

  it("appends the option when the term is not in the question", () => {
    expect(applyClarification("total revenue", "date", "order_date")).toBe("total revenue (order_date)");
    expect(applyClarification("total revenue", null, "order_date")).toBe("total revenue (order_date)");
  });

  it("treats the term and the option as plain text", () => {
    expect(applyClarification("price (usd) now", "(usd)", "a$&b")).toBe("price (usd) now (a$&b)");
    expect(applyClarification("show date", "date", "a$&b")).toBe("show a$&b");
  });
});