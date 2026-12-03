<div align="center">
  <img src="flowops-ai/frontend/public/flowops-logo.png" alt="FlowOps logo" width="104" />
  <h1>FlowOps</h1>
  <p><strong>From meeting notes to action.</strong></p>
  <p>One workspace for incidents, decisions, and the work that follows.</p>
  <p>
    <img alt="Python" src="https://img.shields.io/badge/Python-3.11-171717?style=flat-square" />
    <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-Backend-171717?style=flat-square" />
    <img alt="React" src="https://img.shields.io/badge/React-Frontend-171717?style=flat-square" />
    <img alt="Gemini" src="https://img.shields.io/badge/Gemini-AI-171717?style=flat-square" />
    <img alt="SQLite" src="https://img.shields.io/badge/SQLite-Storage-171717?style=flat-square" />
  </p>
  <p><a href="#quick-start">Quick start</a> - <a href="#how-it-works">Workflow</a> - <a href="#evaluation">Evaluation</a> - <a href="#deployment">Deployment</a></p>
  <p>MoMo TechDay 2026 - AI Assistant</p>
</div>

---

## Overview

**FlowOps is an AI-powered operations copilot that turns unstructured operational information into structured, human-reviewed work.**

Incidents, meeting decisions, and field updates often remain scattered across notes and conversations. Teams must reconstruct what happened, who owns each action, and whether the issue has been resolved.

FlowOps brings these activities into a single workspace. It helps teams extract proposed cases and tasks, retrieve related incidents, track responsibilities, and preserve the evidence behind operational decisions. AI assists with understanding and drafting; people remain responsible for approval and verification.

### Live demo

**Application:** [momo-challenge.vercel.app](https://momo-challenge.vercel.app/)

No account is required for the demo. Use fictional operational data only; the current demo is a shared workspace.

<!-- Add a link to the actual demo video and one real product screenshot when available. Example: ![FlowOps workspace](docs/assets/dashboard.webp). Do not add links to files that do not exist. -->

## What you can do

| Capability | Description |
| :--- | :--- |
| **Incident capture** | Convert complaints and operational notes into structured case proposals. |
| **Meeting intelligence** | Analyze text or transcribed meeting audio to identify decisions and proposed tasks. |
| **Human approval** | Review and confirm AI proposals before creating operational records. |
| **Task board** | Track responsibilities, deadlines, and task status. |
| **Incident search** | Retrieve similar historical incidents through keyword-based matching. |
| **Contextual AI chat** | Ask operational questions and access supported assistant skills. |
| **Evidence and resolution** | Attach field evidence, review verified information, and draft resolution summaries or replies. |
| **Operations dashboard** | Review cases, pending work, follow-up needs, and analytics. |

## How it works

```mermaid
flowchart TD
    A[Complaint / meeting / field update] --> B[Text input or Whisper transcription]
    B --> C[AI proposal engine]
    C --> D[Structured proposals and validation]
    D --> E{Human review}
    E -->|Approve| F[Case and task records]
    E -->|Revise| D
    F --> G[Track work and attach evidence]
    G --> H[Verify and resolve]
    H --> I[Operational memory]
    I -->|Retrieve similar cases| C
```

The assistant is designed to support decisions rather than make them autonomously. Generated replies are drafts, and AI-generated proposals require confirmation before being committed as operational work.

### Example workflow

1. Open the workspace and submit a meeting note such as: `Máy đóng gói A rung bất thường. Lan kiểm tra máy, Huy kiểm định 10 sản phẩm lỗi.`
2. Review the proposed incident and action items, including any missing information or conflicting details.
3. Confirm the proposal to create the appropriate records.
4. Track the resulting tasks and add field evidence as work progresses.
5. Review verified information before resolving the case. Use Incident Search to find related historical cases.

## Architecture

```mermaid
flowchart LR
    U[User] --> UI[React + Vite]
    UI -->|REST / HTTPS| API[FastAPI]
    API --> S[Workflow and service layer]
    S --> DB[(SQLite)]
    S --> F[Evidence files]
    S --> AI[AI proposal engine]
    AI --> LLM[Gemini API]
    AI --> RULE[Offline rules]
    S --> ASR[Faster Whisper]
    S --> RET[Keyword retrieval]
    RET --> DB
```

| Layer | Technology |
| :--- | :--- |
| Frontend | React 18, Vite 6, JavaScript, CSS |
| Backend | Python, FastAPI, Pydantic, Uvicorn |
| Persistence | SQLite, SQLAlchemy |
| AI | Google Gemini API, structured prompts, validation, offline heuristics |
| Speech recognition | faster-whisper / Whisper |
| Retrieval | Normalized keyword matching against historical cases |
| Deployment | Vercel, Railway, Docker |
| Testing | pytest, HTTPX, Vite production build |

The AI engine supports Gemini and offline operation. It includes retry and fallback mechanisms for unavailable model calls. Some assistant skills use local rules or simulated integrations rather than live external services.

## Quick start

### Prerequisites

- Python 3.11 (matches the backend Docker image)
- Node.js 22 and npm (recommended for the frontend)
- A Gemini API key for live AI inference; offline mode does not require one

### 1. Configure the backend

Run these commands from the repository root.

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

For local development without a cloud API key:

```dotenv
AI_MODE=offline
GEMINI_API_KEY=
```

For live AI, edit the same **root `.env`**:

```dotenv
AI_MODE=gemini
GEMINI_API_KEY=YOUR_ACTUAL_API_KEY
GEMINI_MODEL=gemini-3.5-flash
```

### 2. Initialize the database and run the API

```bash
python -m backend.db.bootstrap
python -m uvicorn backend.main:app --reload --port 8000
```

For a fresh local demo database with the built-in sample case, run `python -m backend.db.init_db` instead of the bootstrap command. That demo initialization includes assertions intended for a fresh database; use the idempotent bootstrap for existing deployments.

- API: <http://127.0.0.1:8000>
- Interactive API documentation: <http://127.0.0.1:8000/docs>
- Health check: <http://127.0.0.1:8000/health>
- Database readiness: <http://127.0.0.1:8000/ready>

### 3. Run the frontend

Open a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173> and select **Get started**. Vite proxies local API requests to FastAPI on port 8000.

## Deployment

### Railway — backend

Deploy the repository root using the provided `Dockerfile` and `railway.json`. Attach a persistent volume at `/data`, run one instance with one Uvicorn worker, and generate an HTTPS domain for the API. The startup command bootstraps the database before launching the server.

In the Railway backend service's **Variables** tab, configure:

| Variable | Recommended demo value |
| :--- | :--- |
| `AI_MODE` | `gemini` |
| `GEMINI_API_KEY` | Private secret from Google AI Studio |
| `GEMINI_MODEL` | A verified available model ID |
| `GEMINI_FALLBACK_MODELS` | Optional comma-separated verified model IDs |
| `DEBUG` | `false` |
| `CORS_ORIGINS` | Actual Vercel frontend HTTPS origin (no trailing path) |
| `DATABASE_PATH` | `/data/flowops.db` |
| `UPLOAD_DIR` | `/data/uploads` |
| `ASR_CACHE_DIR` | `/data/asr-cache` |
| `ASR_MODEL` | `base` |
| `ASR_DEVICE` | `cpu` |
| `RATE_LIMIT_ENABLED` | `true` |
| `API_REQUESTS_PER_MINUTE` | `120` |
| `AI_REQUESTS_PER_MINUTE` | `12` |
| `LIVE_REQUESTS_PER_MINUTE` | `45` |
| `HEAVY_REQUEST_CONCURRENCY` | `1` |
| `SEED_DEMO_DATA` | `true` for the demonstration |

Keep the provider key private and restrict its use to the intended API. Configure provider quotas and monitoring separately: application rate limits and model allowlists do not guarantee zero billing. CPU-based audio transcription may take time, especially when downloading model weights on first use.

### Vercel — frontend

| Setting | Value |
| :--- | :--- |
| Root directory | `frontend` |
| Framework | Vite |
| Install command | `npm ci` |
| Build command | `npm run build` |
| Output directory | `dist` |
| `VITE_API_BASE_URL` | Actual Railway HTTPS origin, without `/api` |

Redeploy after changing build-time frontend variables. Set the actual Vercel origin in Railway's `CORS_ORIGINS` and redeploy the backend as needed. The browser must never receive the Gemini API key.

## Evaluation

### Held-out action-item detection

The repository's saved AMI benchmark covers 20 windows from 12 meetings. It measures **window-level action-item detection**, not the accuracy of every extracted task or of the complete workflow.

| Method | Precision | Recall | F1 |
| :--- | ---: | ---: | ---: |
| Offline heuristics | 83.33% | 50.00% | 62.50% |
| Gemini (`gemini-3.5-flash-lite`) | 72.73% | 80.00% | **76.19%** |

Gemini improved F1 by 13.69 percentage points and increased recall at the cost of precision. The saved benchmark records 20 actual Gemini calls without offline fallback. The small sample limits generalization. These figures are historical results, not a fresh production measurement.

A separate team-authored synthetic offline regression benchmark recorded 30/30 passing cases. It measures rule-based behavior, not live Gemini accuracy.

See [evaluation notes](docs/evaluation.md) and the saved summaries in `sample_data/real_corpus/evaluation/heldout_test/`.

### Run tests

Set `AI_MODE=offline` in the root `.env` (and ensure an externally set `AI_MODE` does not override it) before running the offline checks:

```bash
python -m compileall -q ai backend scripts
python -m pytest backend/tests ai/tests -q
python -m ai.evaluation
```

Frontend production build:

```bash
cd frontend
npm ci
npm run build
```

## Repository structure

```text
FlowOps/
├── ai/                 # Proposal engine, prompts, model integration and tests
├── backend/            # API, database, services, schemas and tests
├── frontend/           # React workspace, logo and Vercel configuration
├── docs/               # Architecture, API contract, evaluation and limitations
├── sample_data/        # Demo fixtures and saved benchmark summaries
├── scripts/            # Evaluation and deployment checks
├── .env.example        # Public configuration template; no credentials
├── .gitignore
├── .dockerignore
├── Dockerfile
├── railway.json
└── requirements.txt
```

## Third-party resources and AI disclosure

Prepared for the [MoMo TechDay 2026](https://techday.momo.vn/topic.html) submission.

### Libraries and services

| Resource | Use |
| :--- | :--- |
| [React](https://github.com/facebook/react), [Vite](https://github.com/vitejs/vite) | Web interface and build tooling |
| [FastAPI](https://github.com/fastapi/fastapi), [Uvicorn](https://github.com/encode/uvicorn), [Pydantic](https://github.com/pydantic/pydantic), [pydantic-settings](https://github.com/pydantic/pydantic-settings) | REST API, server and validation |
| [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy), [SQLite](https://www.sqlite.org/) | Database access and persistence |
| [python-multipart](https://github.com/Kludex/python-multipart), [python-dotenv](https://github.com/theskumar/python-dotenv) | Form uploads and environment configuration |
| [Google Gen AI SDK](https://github.com/googleapis/python-genai), [Gemini API](https://ai.google.dev/) | Model inference and structured proposals |
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Whisper](https://github.com/openai/whisper) | Speech-to-text and pretrained model weights |
| [pytest](https://github.com/pytest-dev/pytest), [HTTPX](https://github.com/encode/httpx) | Automated checks |
| [Docker](https://www.docker.com/), [Railway](https://railway.com/), [Vercel](https://vercel.com/) | Build and hosting services |
| [Shields.io](https://shields.io/), Mermaid (GitHub rendering) | Documentation badges and diagrams |

See `requirements.txt` and `frontend/package-lock.json` for dependency declarations and resolved frontend packages. Third-party resources retain their respective terms and licenses.

## Team

Built for MoMo TechDay 2026.

**Contributors:** Bùi Minh Khang - Team leader, Nguyễn Minh Quốc - member, Nguyễn Đăng Hoàng Phú - member.


---

<div align="center">
  <strong>FlowOps.</strong><br />
  Capture. Trace. Follow up.
</div>
