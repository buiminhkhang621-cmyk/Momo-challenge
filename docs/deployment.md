# Deployment: Vercel and Railway


## Paths

- Railway build root: repository root, Dockerfile `Dockerfile`, config `railway.json`.
- Vercel root directory: `frontend`; build `npm ci && npm run build`, output `dist`.
- Remove any old `flowops-ai` root prefix in hosting dashboards before deploying this structure.
- Locally, the existing root `.venv` is preserved. Legacy ignored `.env`, databases, uploads, and dependency 
## Backend public demo

Run one replica and one Uvicorn worker. Bootstrap schema before startup. The Docker image defaults to the following settings; explicitly set them in Railway as existing variables override image defaults:

```dotenv
DEMO_MODE=true
AI_MODE=offline
RATE_LIMIT_ENABLED=true
SEED_DEMO_DATA=true
DATABASE_PATH=/data/flowops-demo.db
UPLOAD_DIR=/data/demo-uploads
ASR_CACHE_DIR=/data/asr-cache
CORS_ORIGINS=https://momo-challenge.vercel.app
API_REQUESTS_PER_MINUTE=120
AI_REQUESTS_PER_MINUTE=12
LIVE_REQUESTS_PER_MINUTE=45
HEAVY_REQUEST_CONCURRENCY=1
```

Use a fresh synthetic database and empty upload directory. Demo mode does not sanitize existing content. No Gemini key is needed. Remove unused keys from the demo service. Whisper is not used in demo mode. `GET /health` reports service/demo status; `GET /ready` checks the schema. Railway probes `/ready`.

Mount persistent storage at `/data` if retaining a demo between restarts. Configure the volume in the hosting dashboard and verify it is actually mounted; a repository declaration alone is not verification. `python -m backend.db.bootstrap` is idempotent and preserves existing data. For a fresh demo, stop the service and select a new database path rather than deleting a live database. No scheduled reset is needed for a read-only demo.

## Frontend

Set `VITE_API_BASE_URL` to the public HTTPS backend origin, with no `/api` suffix, then rebuild. The workspace shows backend status and public-demo restrictions. Vite proxies `/api`, `/health`, and `/ready` during development. Never put backend keys in a `VITE_` variable.

## Cost controls

In Railway, configure a usage alert and a hard usage limit suitable for your budget. The brief suggests $5/month and $10/month respectively; these are owner-selected budgets, not measured project costs or guaranteed prices. Hard limits can stop services. See [Railway cost control](https://docs.railway.com/pricing/cost-control).

Consider [Railway Serverless](https://docs.railway.com/deployments/serverless) for idle sleeping; test cold starts and check that application traffic does not keep the service awake. Frontend health polling occurs only while the workspace is open. Confirm current plan support, replica count, storage costs, and provider quotas in your accounts.

Outside demo mode, configure provider-side Gemini quotas/billing controls and authentication before exposing writes or paid inference. The model-name guard does not guarantee a free model or cap spending.

## Validation

```bash
docker build -t flowops:0.1.0 .
docker run --rm -p 8000:8000 flowops:0.1.0
```

Check `/health` and `/ready`, then build the frontend with the backend URL. Run `npm run smoke` from `frontend` against the running backend. Verify allowed-origin CORS, 403 for public writes/audio, 429 with `Retry-After`, and absence of private data before switching traffic.
