// Real-API smoke test: node scripts/smoke-api.mjs  (backend must be running)
// Optional: API_BASE=https://your-backend.up.railway.app node scripts/smoke-api.mjs
const BASE = (process.env.API_BASE || "http://127.0.0.1:8000").replace(/\/$/, "");
const checks = [
  ["GET /health", "/health"],
  ["GET cases", "/api/cases?limit=100", d => Array.isArray(d.items)],
  ["GET tasks", "/api/tasks?limit=100", d => Array.isArray(d.items)],
  ["GET follow-up", "/api/follow-up/tasks?due_within_days=2", d => d.summary && "overdue_count" in d.summary],
  ["POST search", "/api/search/cases", d => Array.isArray(d.items), { query: "machine", top_k: 5 }],
  ["POST ai chat", "/api/ai/chat", d => typeof d.answer === "string", { message: "Which issues came up with machine A?" }],
  ["GET analytics", "/api/analytics/overview", d => d && d.success === true && d.data && typeof d.data.cases.total === "number" && Array.isArray(d.data.incident_trend)],
];
let failed = 0;
for (const [name, path, test, body] of checks) {
  try {
    const res = await fetch(BASE + path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
    const json = await res.json().catch(() => null);
    const data = json?.data ?? json;
    const ok = res.ok && json?.success !== false && (!test || test(data));
    if (!ok) failed++;
    console.log(`${ok ? "PASS" : "FAIL"}  ${name}  (HTTP ${res.status})`);
  } catch (e) { failed++; console.log(`FAIL  ${name}  (${e.message})`); }
}
console.log(failed ? `\n${failed} check(s) failed` : "\nAll checks passed");
process.exit(failed ? 1 : 0);
