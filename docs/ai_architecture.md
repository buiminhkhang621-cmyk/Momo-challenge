# AI architecture

The AI package produces structured proposals. It does not write operational records, change workflow status, or send email. The backend handles persistence after human approval; the frontend collects the review.

| Module | Responsibility |
| --- | --- |
| `config.py` | Environment and root `.env`; public demo forces offline mode |
| `prompts/*.json`, `prompt_loader.py` | Prompts, output schemas, and examples |
| `llm_client.py` | Gemini JSON output, retries, model fallback |
| `extraction.py` | Cases, tasks, dates, grounding checks |
| `matching.py`, `memory.py` | Normalized lexical retrieval and matching |
| `resolution.py` | Evidence-based summaries and reply drafts |
| `engine.py` | Adapters for backend proposal schemas |
| `asr.py` | Optional local Whisper audio transcription |

A request runs offline unless Gemini is explicitly configured outside demo mode. Outputs undergo enum/date normalization and checks against source text. Unsupported owners, quantities, and task IDs are removed or flagged. Failed model calls fall back to offline rules and return warnings. The backend adds traceable sources and exposes approval endpoints. Demo mode permits proposal previews but rejects operational writes.

Offline heuristics and lexical retrieval have limited language coverage and no calibrated confidence estimates. See [limitations](limitations.md) and [evaluation](evaluation.md).
