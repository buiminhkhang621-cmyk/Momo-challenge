# <img src="frontend/public/flowops-logo.png" alt="FlowOps logo" width="36" /> FlowOps

AI-powered operational intelligence and workflow management. Turn meetings, incidents, and field reports into structured, traceable work with human review.

[Live demo](https://momo-challenge.vercel.app/)

<br />

![FlowOps workspace](web.png)

Built with Python, FastAPI, React, SQLite, Gemini, and Whisper. Core development is complete; maintenance focuses on fixes and security updates.

## Overview

FlowOps extracts case and task proposals, retrieves related incidents, and tracks evidence through resolution. People review proposals before saving records. AI output is advisory, and generated replies remain drafts.

## Key features

- Incident and action-item extraction from text or local Whisper transcription.
- Structured proposals with validation, missing-field warnings, and offline fallback.
- Human approval, task tracking, evidence records, and resolution workflows.
- Keyword-based incident retrieval with source citations.
- Operations dashboard and contextual assistant.

The public demo configuration is read-only, uses offline AI, and disables audio. Use fictional data only. Run locally with `DEMO_MODE=false` for approval, persistence, and audio workflows. Existing hosted deployments need the new configuration deployed before these safeguards take effect.

## System architecture

![alt text](architecture.png)

## Quick start

Run commands from the repository root. Python 3.11 and Node.js 22 are the CI targets.

```bash
python -m venv .venv
# macOS / Linux
source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
cp .env.example .env
# PowerShell: Copy-Item .env.example .env
```

The template starts in public demo mode with offline AI. For the complete local workflow, set `DEMO_MODE=false` in `.env`. No Gemini key is required for offline use.

```bash
python -m backend.db.bootstrap
python -m uvicorn backend.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`; API docs are at `http://127.0.0.1:8000/docs`. Vite proxies `/api` and `/health` to the backend. Whisper downloads its configured model on first use; text-only offline operation does not need a model download.

## Usage example

Paste: `Machine A is vibrating. Lan will inspect the machine tomorrow.` Review the proposed incident, tasks, owners, and dates. In local mode, approve the proposal, track tasks, attach evidence, and review the facts before resolving the incident. In public demo mode, proposals can be previewed but cannot be saved.

## Evaluation

Historical AMI action-item detection results cover **20 windows from 12 meetings**, at window level:

| Mode | Precision | Recall | F1 |
| --- | ---: | ---: | ---: |
| Offline | 83.33% | 50.00% | 62.50% |
| Gemini | 72.73% | 80.00% | 76.19% |

These saved results are a small diagnostic, not a new run or a measure of whole-system accuracy. Only aggregate summaries are distributed. Raw third-party corpora and historical per-window outputs are excluded pending permission review.

Run the synthetic regression suite:

```bash
python -m compileall -q ai backend scripts
python -m pytest backend/tests ai/tests -q
python -m ai.evaluation
cd frontend
npm ci
npm run build
# With the backend running:
npm run smoke
```

## Project structure

```text
.github/workflows/   CI and mandatory secret scanning
ai/                 Extraction, matching, prompts, and ASR
backend/            API, persistence, and workflow services
frontend/           React application
docs/               Deployment, evaluation, and release notes
sample_data/        Synthetic fixtures and aggregate benchmark summaries
scripts/            Evaluation and maintenance utilities
```

# Contributors

FlowOps was built by the following team:

| Contributor | Role | Contributions |
| --- | --- | --- |
| Bùi Minh Khang | Team lead | Backend, SQL, frontend |
| Nguyễn Đăng Hoàng Phú | Member | FastAPI, frontend |
| Nguyễn Minh Quốc | Member | AI |


## Documentation

- [Deployment and cost controls](docs/deployment.md)
- [AI architecture](docs/ai_architecture.md)
- [API contract](docs/api_contract.md)

## License and acknowledgements

Project source is available under the [MIT License](LICENSE), selected with contributor agreement. Third-party datasets, dependencies, model weights, and artwork retain their own terms; review their provenance before distribution.

Originally built for MoMo TechDay 2026. See [Contributors](CONTRIBUTORS.md) for team roles and contributions.

