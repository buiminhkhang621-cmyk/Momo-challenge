# FlowOps AI — Security & Trust Model

> This document describes the security design and operational boundaries of the FlowOps AI demo. It is **guidance for owners**, not a promise of production-grade security.

## 1. Trust boundaries

- **No authentication.** There is no login, session, role, or identity provider. Any caller who can reach the backend can call every route. Treat the backend as **publicly reachable**.
- **No authorization.** All users share the same data view. Do not store real customer data, personal data, or secrets in the demo database.
- **Backend ↔ frontend boundary.** The Vercel frontend calls the Railway backend over HTTPS via `VITE_API_BASE_URL`. The frontend secret `VITE_API_BASE_URL` is a public URL, not a credential. Never bake `GEMINI_API_KEY` or other backend secrets into the frontend.
- **AI boundary.** The AI engine (Gemini mock/offline) only produces proposals. It never writes to the database and never acts autonomously. A human must approve every write (`/api/cases/approve`, `/api/cases/{case_id}/tasks/approve`).

## 2. Authentication & authorization

- Not implemented. Intentionally absent for the MVP demo.
- Do **not** enable self-registration or impersonation without adding auth first.
- All mutating endpoints accept the caller-supplied `actor` string at face value; `actor` is audited only as an event field, not verified.

## 3. Data retention

- Database: SQLite file (`DATABASE_PATH`, default `/data/flowops.db` on Railway volume). Cases, tasks, evidence, sources, events are retained indefinitely until manually deleted.
- Uploads: stored under `UPLOAD_DIR` (default `/data/uploads` on Railway volume). Images are retained with their Evidence record; no automatic expiry or purge.
- No backups are scheduled by the app. Owners must back up `/data/flowops.db` and `/data/uploads` externally if retention matters.
- Reset: delete `/data/flowops.db` and restart; `python -m backend.db.bootstrap` recreates the schema idempotently.

## 4. Abuse protection

- **Rate limiting.** `DemoRateLimitMiddleware` is process-global, in-memory, single-worker. Categories:
  - `general`: all non-GET mutating API routes (`api_requests_per_minute`).
  - `ai`: `/api/ai/*` chat/extract/draft/similar/match/analyze-field routes (`ai_requests_per_minute`).
  - `live`: `/api/meetings/live/transcribe` and `/api/meetings/analyze` (`live_requests_per_minute`).
  - Heavy-gate concurrency: only one heavy (transcribe/analyze) request at a time (`heavy_request_concurrency`).
- Rate limiting is **off by default** (`rate_limit_enabled=false`). Turn it on at the host for public demos.
- Throttled responses include `Retry-After`; CORS exposes `Retry-After` so the browser can surface it.
- **Paid API guard.** `SafeAIRouter` blocks paid model prefixes (`gpt-4/5`, `o1/o3`, `claude-`, `gemini-pro-paid`, `text-embedding-3-large`) unless `AI_ALLOW_PAID_MODELS=true`. Default free models only.
- **Input size caps.** Each AI skill has `max_input_chars`; oversized input is truncated with a warning, not silently dropped.

## 5. Evidence storage safety

- Storage key: `UUID + validated suffix` under `UPLOAD_DIR`. Original filenames are never used on disk.
- Atomic exclusive write (`"xb"` mode): never clobbers an existing file.
- Upload-root containment: resolved path must stay inside `UPLOAD_DIR`; `..`, absolute paths, and escaping symlinks are rejected.
- Byte/MIME/extension validation: content is checked against magic bytes (JPEG/PNG/WEBP), not just extension.
- Rollback + orphan cleanup: if the DB transaction fails after a file is written, the file is deleted to avoid orphans.
- File download path is containment-checked against `UPLOAD_DIR`.

## 6. Owner incident-response placeholder

If the public demo is abused or data is leaked:

1. Rotate `GEMINI_API_KEY` immediately if exposed; regenerate any backend secrets.
2. Scale Railway to zero / remove the public domain to stop traffic.
3. Inspect `/data/flowops.db` and `/data/uploads` for unexpected content; delete unknown rows/files.
4. Restore from the last known-good backup or re-bootstrap an empty DB.
5. Re-enable rate limiting (`rate_limit_enabled=true`) and lower `ai_requests_per_minute` before redeploying.
6. Record the incident and affected time window; notify any potentially affected parties per internal policy.

*(Owner-controlled: no automated paging/on-call is configured for this demo.)*

## 7. Backup & reset

- Backup: copy `/data/flowops.db` and `/data/uploads` to offbox storage on a schedule you control.
- Reset: stop the service, remove `/data/flowops.db` (and optionally `/data/uploads`), restart. Bootstrap recreates schema and seeds demo data unless `SEED_DEMO_DATA=false`.

## 8. Secret rotation

- Backend secrets live in environment variables (Railway variables or `.env`), never in code: `GEMINI_API_KEY`, `DATABASE_PATH`, `UPLOAD_DIR`, `SEED_DEMO_DATA`.
- Frontend config lives in Vercel environment variables: `VITE_API_BASE_URL`.
- Rotate `GEMINI_API_KEY` via the Google Cloud console, then update the Railway variable and redeploy. No restart ordering is required beyond a normal redeploy.
- Never commit `.env` or real keys to GitHub. `.env` is gitignored; `.env.example` files are safe templates.

## 9. What is NOT covered

- No transport-layer mutual TLS beyond HTTPS.
- No WAF, bot management, or DDoS mitigation beyond in-process rate limits.
- No encryption-at-rest for SQLite or uploads beyond host/volume encryption provided by Railway.
- No third-party penetration test or compliance certification (SOC2, ISO, etc.).
