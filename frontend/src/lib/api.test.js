
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, askQuestion, describeError, listDatasets } from "./api.js";

const json = (body, init = {}) =>
  new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" }, ...init });

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("returns parsed JSON on success and posts the question", async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ status: "success" }));
    vi.stubGlobal("fetch", fetchMock);

    expect(await askQuestion("demo_sales", "hi")).toEqual({ status: "success" });
    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toMatch(/\/datasets\/demo_sales\/ask$/);
    expect(JSON.parse(options.body)).toEqual({ question: "hi" });
  });

  it("turns a 429 into an ApiError with the Retry-After seconds", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: "slow down" }, { status: 429, headers: { "retry-after": "7" } })));
    await expect(listDatasets()).rejects.toMatchObject({ status: 429, retryAfter: 7, message: "slow down" });
  });

  it("flattens FastAPI validation errors (422)", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(json({ detail: [{ msg: "too short" }, { msg: "bad" }] }, { status: 422 })));
    await expect(listDatasets()).rejects.toMatchObject({ status: 422, message: "too short; bad" });
  });

  it("reports an unreachable API as status 0", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(listDatasets()).rejects.toMatchObject({ status: 0 });
  });
});

describe("describeError", () => {
  it("explains rate limits and server configuration problems", () => {
    expect(describeError(new ApiError("x", 429, 7))).toContain("about 7 seconds");
    expect(describeError(new ApiError("x", 429))).toContain("Wait a minute");
    expect(describeError(new ApiError("GROQ_API_KEY is not set", 503))).toContain("not configured");
    expect(describeError(new ApiError("bad model", 502))).toContain("bad model");
    expect(describeError(new ApiError("Dataset not found", 404))).toBe("Dataset not found");
    expect(describeError(new Error("boom"))).toBe("boom");
  });
});