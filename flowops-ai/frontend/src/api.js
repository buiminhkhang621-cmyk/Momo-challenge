// Vite proxies /api to FastAPI in development. In production the browser
// must call the public backend HTTPS origin (configured on Vercel at build time).
const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").trim().replace(/\/$/, "");

function assertConfiguredBackend() {
  if (import.meta.env.PROD && !API_BASE) {
    throw new Error("FlowOps API URL is missing. Set VITE_API_BASE_URL in Vercel and redeploy.");
  }
  if (import.meta.env.PROD && API_BASE.startsWith("http://")) {
    throw new Error("FlowOps API must use HTTPS in production. Check VITE_API_BASE_URL.");
  }
}

export async function api(path, { method = "GET", body } = {}) {
  assertConfiguredBackend();
  const isMultipart = typeof FormData !== "undefined" && body instanceof FormData;
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method,
      headers: body === undefined || isMultipart ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : isMultipart ? body : JSON.stringify(body),
    });
  } catch {
    throw new Error(import.meta.env.PROD
      ? "Cannot reach FlowOps API. Check the backend URL, CORS and Railway service health."
      : "Cannot reach FlowOps API. Check that FastAPI is running on port 8000.");
  }
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload?.success === false) {
    const detail = payload?.detail;
    const message = payload?.error?.message ||
      (typeof detail === "string" ? detail : Array.isArray(detail) ? detail.map(e => e.msg).join("; ") : null) ||
      `API request failed (HTTP ${response.status})`;
    throw new Error(message);
  }
  if (!payload) throw new Error("Backend returned invalid JSON.");
  return payload.data ?? payload;
}

export const endpoints = {
  cases: () => api("/api/cases?limit=100"),
  caseDetail: id => api(`/api/cases/${encodeURIComponent(id)}`),
  tasks: () => api("/api/tasks?limit=100"),
  attention: () => api("/api/follow-up/tasks?due_within_days=2"),
  search: query => api("/api/search/cases", { method: "POST", body: { query, top_k: 5 } }),
  chat: message => api("/api/ai/chat", { method: "POST", body: { message } }),
  analyze: form => api("/api/meetings/analyze", { method: "POST", body: form }),
  liveTranscribe: form => api("/api/meetings/live/transcribe", { method: "POST", body: form }),
  check: body => api("/api/readiness/check", { method: "POST", body }),
  approve: body => api("/api/cases/approve", { method: "POST", body }),
  updateTask: (id, changes) => api(`/api/tasks/${encodeURIComponent(id)}`, {
    method: "PATCH", body: changes,
  }),
  status: (id, status) => api(`/api/tasks/${encodeURIComponent(id)}/status`, {
    method: "PATCH", body: { status, actor: "Demo reviewer" },
  }),
};
