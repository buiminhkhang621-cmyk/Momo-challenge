# Frontend update: UX polish & dashboard

Files changed: `src/App.jsx`, `src/GetStarted.jsx`, `src/style.css`, `package.json`; new: `scripts/smoke-api.mjs`, `Update.md`.
No backend change, no new dependency, no login.

- Get Started: text reveal (line by line), staggered fade-in, halftone fade mask (left + bottom). Logo is already HD (1254x1254).
- Dashboard: incident chart by priority, Needs Attention list (overdue + due soon, click opens case), deadline warning badges.
- Task Board: search (title / assignee / case), status tabs with counts, inline edit of title + assignee + due date, deadline badges.
- AI drawer: example question chips, spinner; AI Completed / RAG citations / Meeting Recap unchanged.
- Skeleton loading, smooth drawer open/close, empty and error states with Retry.
- Responsive tweaks for <= 800px and <= 540px.
- Real API check: `npm run smoke` (backend must be running; `API_BASE=https://... npm run smoke` for Railway).
