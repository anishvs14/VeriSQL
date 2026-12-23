import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError, askQuestion, getEvalResults, uploadDataset } from "../lib/api.js";
import AssistantMessage from "./AssistantMessage.jsx";
import ChatPanel from "./ChatPanel.jsx";
import DatasetPicker from "./DatasetPicker.jsx";
import EvalPage from "./EvalPage.jsx";

// Keep the real describeError/ApiError, fake only the functions that call the network.
vi.mock("../lib/api.js", async (importOriginal) => ({
  ...(await importOriginal()),
  askQuestion: vi.fn(),
  getEvalResults: vi.fn(),
  uploadDataset: vi.fn(),
}));

const result = {
  columns: ["category", "revenue"],
  rows: [["Books", 30], ["Games", 70]],
  row_count: 2,
  possibly_truncated: false,
  executed_sql: "SELECT category, SUM(revenue) AS revenue FROM orders GROUP BY category LIMIT 200",
  elapsed_ms: 5,
};
const base = { sql: null, chart_type: "none", result: null, clarifying_question: null, clarification_term: null, clarification_options: [] };
const attempt = (n, status, extra = {}) => ({ attempt: n, thought_process: "t", sql: "SELECT 1", status, error: null, row_count: null, elapsed_ms: 12, ...extra });

const success = {
  ...base,
  question: "q",
  status: "success",
  answer: "Games lead.",
  sql: result.executed_sql,
  chart_type: "bar",
  result,
  attempts: [attempt(1, "execution_error", { error: "Binder Error: no column nope" }), attempt(2, "success", { row_count: 2 })],
};
const clarification = {
  ...base,
  question: "revenue by date",
  status: "needs_clarification",
  answer: 'By "date", do you mean order_date or ship_date?',
  clarifying_question: 'By "date", do you mean order_date or ship_date?',
  clarification_term: "date",
  clarification_options: ["order_date", "ship_date"],
  attempts: [],
};
const demo = { dataset_id: "demo_sales", display_name: "Demo sales", is_demo: true, row_count: 5958, column_count: 12 };

beforeEach(() => vi.clearAllMocks());

describe("AssistantMessage", () => {
  it("shows the answer, the self-correction trace, the SQL and a chart/table toggle", () => {
    render(<AssistantMessage response={success} onClarify={() => {}} disabled={false} />);
    expect(screen.getByText("Games lead.")).toBeTruthy();
    expect(screen.getByText("Answered after 1 self-correction")).toBeTruthy();
    expect(screen.getByText("SQL used")).toBeTruthy();
    expect(screen.getByText("Binder Error: no column nope")).toBeTruthy();
    expect(screen.getByText("Database error")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getByText("Books")).toBeTruthy();
    expect(screen.getByText("2 rows")).toBeTruthy();
  });

  it("shows a failure without a chart", () => {
    const failed = { ...base, question: "q", status: "failed", answer: "I could not.", attempts: [attempt(1, "execution_error", { error: "boom" })] };
    render(<AssistantMessage response={failed} onClarify={() => {}} disabled={false} />);
    expect(screen.getByText("Could not answer")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Chart" })).toBeNull();
  });

  it("offers the clarification options as buttons", () => {
    const onClarify = vi.fn();
    render(<AssistantMessage response={clarification} onClarify={onClarify} disabled={false} />);
    fireEvent.click(screen.getByRole("button", { name: "ship_date" }));
    expect(onClarify).toHaveBeenCalledWith("ship_date");
  });
});

describe("ChatPanel", () => {
  const type = (text) => fireEvent.change(screen.getByLabelText("Your question"), { target: { value: text } });

  it("asks again with the chosen option after a clarification", async () => {
    askQuestion.mockResolvedValueOnce(clarification).mockResolvedValueOnce(success);
    render(<ChatPanel dataset={demo} />);

    type("revenue by date");
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    fireEvent.click(await screen.findByRole("button", { name: "order_date" }));

    expect(await screen.findByText("Games lead.")).toBeTruthy();
    expect(askQuestion).toHaveBeenLastCalledWith("demo_sales", "revenue by order_date");
  });

  it("shows a friendly message when the AI service is rate limited", async () => {
    askQuestion.mockRejectedValueOnce(new ApiError("slow", 429, 7));
    render(<ChatPanel dataset={demo} />);
    type("anything");
    fireEvent.click(screen.getByRole("button", { name: "Ask" }));
    expect((await screen.findByRole("alert")).textContent).toContain("about 7 seconds");
  });

  it("asks an example question when its chip is clicked (demo dataset only)", async () => {
    askQuestion.mockResolvedValue(success);
    render(<ChatPanel dataset={demo} />);
    fireEvent.click(screen.getByRole("button", { name: "What are the top 5 products by total revenue?" }));
    await waitFor(() => expect(askQuestion).toHaveBeenCalledWith("demo_sales", "What are the top 5 products by total revenue?"));
  });

  it("does not show example chips for uploaded datasets", () => {
    render(<ChatPanel dataset={{ ...demo, is_demo: false }} />);
    expect(screen.queryByRole("button", { name: /top 5 products/ })).toBeNull();
  });
});

describe("DatasetPicker", () => {
  it("uploads a CSV, selects the new dataset and shows the temporary-storage notice", async () => {
    uploadDataset.mockResolvedValue({ profile: { dataset_id: "abc123" }, notice: "Uploaded datasets are temporary." });
    const onUploaded = vi.fn();
    const { container } = render(<DatasetPicker datasets={[demo]} selectedId="demo_sales" onSelect={() => {}} onUploaded={onUploaded} />);

    const file = new File(["a,b\n1,2\n"], "mine.csv", { type: "text/csv" });
    fireEvent.change(container.querySelector('input[type="file"]'), { target: { files: [file] } });

    expect(await screen.findByText("Uploaded datasets are temporary.")).toBeTruthy();
    expect(uploadDataset).toHaveBeenCalledWith(file);
    expect(onUploaded).toHaveBeenCalledWith("abc123");
  });

  it("shows upload errors", async () => {
    uploadDataset.mockRejectedValue(new ApiError("Only .csv files are supported.", 400));
    const { container } = render(<DatasetPicker datasets={[demo]} selectedId="demo_sales" onSelect={() => {}} onUploaded={() => {}} />);
    fireEvent.change(container.querySelector('input[type="file"]'), { target: { files: [new File(["x"], "x.csv")] } });
    expect(await screen.findByText("Only .csv files are supported.")).toBeTruthy();
  });
});

describe("EvalPage", () => {
  const report = {
    generated_at: "2026-12-07T10:00:00+00:00",
    dataset_id: "demo_sales",
    model: "llama-3.3-70b-versatile",
    metrics: {
      total_questions: 2, answerable_questions: 1, first_pass_accuracy: 1, post_retry_accuracy: 1,
      recovered_by_retry: 0, avg_attempts: 1, clarification_questions: 1, clarification_accuracy: 0.5,
      failure_types: { clarification_missing: 1 }, accuracy_by_tag: { time: 1 },
    },
    results: [
      { id: "q01", question: "How many orders?", tags: [], expected_status: "success", outcome: "correct", correct: true, first_pass_correct: true, attempts: 1, attempt_statuses: ["success"], sql: "SELECT COUNT(*) FROM sales" },
      { id: "c01", question: "Revenue by date", tags: [], expected_status: "needs_clarification", outcome: "clarification_missing", correct: false, first_pass_correct: false, attempts: 1, attempt_statuses: ["success"], sql: null },
    ],
  };

  it("renders the metrics and the per-question table", async () => {
    getEvalResults.mockResolvedValue(report);
    render(<EvalPage />);
    expect(await screen.findByText("Evaluation results")).toBeTruthy();
    expect(screen.getAllByText("100.0%").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("clarification_missing")).toBeTruthy();
    expect(screen.getByText("How many orders?")).toBeTruthy();
    expect(screen.getByText("Should have asked")).toBeTruthy();
  });

  it("explains how to generate results when none exist (404)", async () => {
    getEvalResults.mockRejectedValue(new ApiError("No evaluation results yet.", 404));
    render(<EvalPage />);
    expect(await screen.findByText("No evaluation results yet.")).toBeTruthy();
    expect(screen.getByText("python -m scripts.run_eval")).toBeTruthy();
  });
});