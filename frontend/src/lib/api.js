// Thin wrapper around fetch for the FastAPI backend.
const BASE_URL = (import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(message, status = 0, retryAfter = null) {
    super(message);
    this.name = "ApiError";
    this.status = status; // 0 = the request never reached the server
    this.retryAfter = retryAfter; // seconds, from the Retry-After header (HTTP 429)
  }
}

function detailToText(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg || JSON.stringify(d)).join("; "); // FastAPI 422
  return "Unexpected error";
}

async function request(path, options) {
  let response;
  try {
    response = await fetch(`${BASE_URL}${path}`, options);
  } catch {
    throw new ApiError(
      `Cannot reach the API at ${BASE_URL}. Is the backend running, and is this page's origin listed in CORS_ORIGINS?`
    );
  }
  if (!response.ok) {
    let detail = response.statusText || `HTTP ${response.status}`;
    try {
      detail = detailToText((await response.json()).detail);
    } catch {
      // the error body was not JSON: keep the status text
    }
    const retry = Number(response.headers.get("retry-after"));
    throw new ApiError(detail, response.status, Number.isFinite(retry) && retry > 0 ? retry : null);
  }
  return response.json();
}

export const listDatasets = () => request("/datasets");

export function uploadDataset(file) {
  const form = new FormData();
  form.append("file", file);
  return request("/datasets/upload", { method: "POST", body: form });
}

export const askQuestion = (datasetId, question) =>
  request(`/datasets/${encodeURIComponent(datasetId)}/ask`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });

export const getEvalResults = () => request("/eval/results");

// Turns an ApiError into a message a non-technical user can act on.
export function describeError(error) {
  if (!(error instanceof ApiError)) return error?.message || "Something went wrong.";
  switch (error.status) {
    case 429: {
      const wait = error.retryAfter ? `Try again in about ${error.retryAfter} seconds.` : "Wait a minute and try again.";
      return `The free AI service is rate limited right now. ${wait}`;
    }
    case 503:
      return `The server's AI service is not configured: ${error.message}`;
    case 502:
      return `The AI service returned an error: ${error.message}`;
    default:
      return error.message;
  }
}