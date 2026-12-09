# FlowOps frontend

Run backend bootstrap and Uvicorn from the repository root as described in [Quick start](../README.md#quick-start). In this directory run `npm ci`, then `npm run dev`. Open `http://localhost:5173`.

Vite proxies `/api`, `/health`, and `/ready` to `http://127.0.0.1:8000`. For production set `VITE_API_BASE_URL` to the public HTTPS backend origin before building with `npm run build`.

`npm run smoke` checks a running backend (`API_BASE` defaults to `http://127.0.0.1:8000`). The workspace reports backend availability and public demo restrictions. Demo mode permits searching and proposal previews; saving changes and audio require a local or protected non-demo backend.
