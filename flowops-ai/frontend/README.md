# FlowOps AI Frontend — Monochrome + HD logo

Includes the updated HD logo at `public/flowops-logo.png`, a Get Started entry page,
Incident Search under the logo, Needs Attention as the dashboard focal point,
Task Board, contextual AI Chat and Case Source drawers.

## Start

Run the FastAPI backend from the repository root:

```bash
python -m uvicorn backend.main:app --reload --port 8000
```

Run the frontend in a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. The `Get started` page appears once per browser tab session.
Click the logo in the sidebar to return to the entry page. No sign-in is required for the demo.

Vite proxies `/api` to `http://127.0.0.1:8000`. If your backend runs elsewhere,
set `VITE_API_BASE_URL` in a local `.env` file.

## Files

- `src/GetStarted.jsx`: one-screen welcome and example workflow
- `src/main.jsx`: session-scoped entry/workspace navigation
- `src/App.jsx`: workspace, search, task board and AI drawers
- `src/api.js`: API client for the existing FlowOps v6 backend
- `src/style.css`: responsive monochrome design system, halftone mask and restrained motion
- `public/flowops-logo.png`: supplied HD emblem

All displayed workflow examples on Get Started are explicitly labeled illustrative;
the workspace lists data retrieved from FastAPI. Audio ASR and AI extraction behavior
depend on the backend's configured integrations.
