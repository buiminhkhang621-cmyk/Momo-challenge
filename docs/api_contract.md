# API contract

FastAPI generates the complete endpoint and schema reference at `/docs` and `/openapi.json`. Treat those generated schemas as authoritative for request fields. Local base URL: `http://127.0.0.1:8000`.

## Conventions

JSON fields use `snake_case`. Dates use `YYYY-MM-DD`, timestamps ISO 8601. Evidence and meeting uploads use multipart form data. Successful responses normally contain `success`, `data`, and `warnings`. Domain errors contain `success: false` and `error: {code, message, details}`; HTTP/framework errors can use `detail`.

## Workflow

| Purpose | Endpoint |
| --- | --- |
| Health and public demo status | `GET /health` |
| Database readiness | `GET /ready` |
| Browse records | `GET /api/cases`, `GET /api/tasks` |
| Case details and sources | `GET /api/cases/{case_id}` |
| Preview case/tasks from a transcript or audio | `POST /api/meetings/analyze` |
| Transcribe a short microphone clip | `POST /api/meetings/live/transcribe` |
| Review and save a new case | `POST /api/cases/approve` |
| Review and save case tasks | `POST /api/cases/{case_id}/tasks/approve` |
| Change task state | `PATCH /api/tasks/{task_id}/status` |
| Change case state | `PATCH /api/cases/{case_id}/status` |
| Add evidence | `POST /api/cases/{case_id}/evidence` |
| Resolve a case | `POST /api/cases/{case_id}/resolve` |
| Search with source citations | `POST /api/search/cases` |
| Assistant | `POST /api/ai/chat` |
| Aggregate metrics | `GET /api/analytics/overview` |

Cases follow `OPEN -> IN_PROGRESS -> PENDING_VERIFICATION -> RESOLVED -> CLOSED`. Tasks follow `TODO -> IN_PROGRESS -> DONE`. Priorities are `LOW`, `MEDIUM`, `HIGH`, or `CRITICAL`. Source types include `COMPLAINT`, `CHAT`, `MEETING`, `FIELD_NOTE`, and `OTHER`.

The proposal engine does not persist its output. Reviewers send edited proposals to approval endpoints. Unsupported dates/owners must remain empty or be flagged for clarification. Source IDs and evidence links preserve the basis for decisions.

## Public demo

`DEMO_MODE=true` returns 403 `DEMO_READ_ONLY` for operational writes, audio transcription, and external search. Read-only POST operations are explicitly allowlisted in `backend/demo.py`. Meeting analysis accepts fictional text but rejects audio. All API bodies are capped before parsing (256 KiB in demo), returning 413 when exceeded. Rate-limited requests return 429 and `Retry-After`; health/readiness remain available.

There is no authentication: caller-supplied actor labels are not verified identities. The full write workflow is intended for local use or a separately protected deployment.
