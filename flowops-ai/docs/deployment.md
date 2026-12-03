# FlowOps AI — Deployment (Vercel + Railway)

> Owner-controlled guidance. No deployment happens without explicit approval.

## Targets

- **Frontend:** Vercel (static SPA). Build output in `frontend/dist`. Rewrites all routes to `/index.html`. No secrets baked in; `VITE_API_BASE_URL` set in Vercel project settings.
- **Backend:** Railway (single Docker container). Builds from `Dockerfile`. Runs `python -m backend.db.bootstrap && uvicorn backend.main:app --workers 1`. One worker because SQLite + Whisper are not fan-out safe.
- **Persistent volume:** Railway volume `flowops-data` mounted at `/data`. `DATABASE_PATH=/data/flowops.db`, `UPLOAD_DIR=/data/uploads`, `ASR_CACHE_DIR=/data/asr-cache`.

## Environment variables (backend, Railway)

| Variable | Purpose | Default |
|---|---|---|
| `DATABASE_PATH` | SQLite DB file on the volume | `/data/flowops.db` |
| `UPLOAD_DIR` | Evidence upload directory | `/data/uploads` |
| `ASR_CACHE_DIR` | Whisper model cache | `/data/asr-cache` |
| `SEED_DEMO_DATA` | Seed demo cases/tasks on bootstrap | `true` |
| `GEMINI_API_KEY` | Optional real Gemini key | (unset -> offline/mock) |
| `AI_MODE` | `offline` or `gemini` | `offline` |
| `AI_ALLOW_PAID_MODELS` | Allow paid models (demo safety) | `false` |
| `RATE_LIMIT_ENABLED` | Turn on demo rate limiter | `false` |
| `API_REQUESTS_PER_MINUTE` | General mutating route limit | `120` |
| `AI_REQUESTS_PER_MINUTE` | AI route limit | `12` |
| `LIVE_REQUESTS_PER_MINUTE` | Live/transcribe limit | `45` |
| `HEAVY_REQUEST_CONCURRENCY` | Heavy request concurrency | `1` |
| `CORS_ORIGINS` | Allowed frontend origins | `http://localhost:5173,...` |

## Environment variables (frontend, Vercel)

| Variable | Purpose |
|---|---|
| `VITE_API_BASE_URL` | Public HTTPS URL of the Railway backend (no `/api` suffix) |

## Bootstrap

`python -m backend.db.bootstrap` is idempotent: existing Cases and Tasks are preserved. Run once on deploy before uvicorn.

## Health / readiness

- `GET /health` — returns `ok`.
- `GET /ready` — verifies DB reachability and schema bootstrap (Railway readiness probe).

## Do not deploy without approval

Cloud config (Railway service, Vercel project, domain, env values) is owner-controlled. This repo only documents the intended configuration.
