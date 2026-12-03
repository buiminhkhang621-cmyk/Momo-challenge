# FlowOps AI — Third-party & External Dependencies

## Backend (Python)

| Package | Purpose | License (approx.) | Notes |
|---|---|---|---|
| FastAPI | Web framework | MIT | API layer |
| Uvicorn | ASGI server | BSD-3 | Runs backend (1 worker) |
| SQLAlchemy | ORM | MIT | SQLite access |
| pydantic / pydantic-settings | Settings & validation | MIT | Config model |
| python-multipart | multipart form parsing | MIT | Evidence uploads |
| faster-whisper / ctranslate2 | Speech-to-text (optional) | MIT / Apache-2.0 | Local ASR, CPU only |
| libgomp1 (system) | OpenMP runtime for ctranslate2 | GPL-3 (system lib) | Installed via apt in Docker |
| google-genai | Gemini client (optional) | Apache-2.0 | Only if `AI_MODE=gemini` + key |

## Frontend (Node)

| Package | Purpose | License (approx.) |
|---|---|---|
| React | UI framework | MIT |
| react-dom | React DOM renderer | MIT |
| Vite | Build/dev server | MIT |

## External services (optional, owner-controlled)

- **Railway:** hosts the backend Docker container + persistent volume (`/data`).
- **Vercel:** hosts the frontend static SPA.
- **Google Gemini API:** optional real AI backend when `AI_MODE=gemini` and `GEMINI_API_KEY` is set. Not used by default (offline/mock).
- No other third-party services are called by default.

## Data sent to third parties

- Offline/mock mode: nothing leaves the host.
- Gemini mode: raw text from cases/tasks/meetings may be sent to Google. Do not send real customer data or PII on the free tier (per `limitations.md`).

## No auth / no PII

- The demo has no authentication. Do not store real customer or personal data.
- Third-party services receive only what you configure them to receive.
