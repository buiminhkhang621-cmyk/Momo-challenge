"""Small in-memory rate limit for one-instance public hackathon demos.

This is NOT a substitute for authentication or a shared-store gateway rate
limiter. It is intentionally process-global and applied per endpoint category
so proxy IP headers cannot bypass it. Run one Uvicorn worker with SQLite.
"""

import threading
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse


class DemoRateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, *, enabled: bool, general_limit: int, ai_limit: int, live_limit: int, heavy_concurrency: int = 1):
        super().__init__(app)
        self.enabled = enabled
        self.limits = {
            "general": max(1, general_limit),
            "ai": max(1, ai_limit),
            "live": max(1, live_limit),
        }
        self.windows = defaultdict(deque)
        self.lock = threading.Lock()
        self.heavy_gate = threading.BoundedSemaphore(max(1, heavy_concurrency))

    async def dispatch(self, request, call_next):
        if not self.enabled or request.method in {"GET", "HEAD", "OPTIONS"}:
            return await call_next(request)
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)

        categories = ["general"]
        if path == "/api/meetings/live/transcribe":
            categories.append("live")
        elif path in {"/api/meetings/analyze", "/api/ai/chat", "/api/ai/extract-case", "/api/ai/extract-tasks", "/api/ai/draft-reply", "/api/ai/similar-cases", "/api/ai/match-task", "/api/ai/analyze-field"}:
            categories.append("ai")

        now = time.monotonic()
        with self.lock:
            for category in categories:
                window = self.windows[category]
                while window and window[0] <= now - 60:
                    window.popleft()
                if len(window) >= self.limits[category]:
                    retry_after = max(1, int(60 - (now - window[0])) + 1)
                    return JSONResponse(
                        status_code=429,
                        headers={"Retry-After": str(retry_after)},
                        content={"success": False, "error": {
                            "code": "RATE_LIMITED",
                            "message": "FlowOps demo is busy. Please retry shortly.",
                            "details": [],
                        }},
                    )
            for category in categories:
                self.windows[category].append(now)
        heavy = path in {"/api/meetings/live/transcribe", "/api/meetings/analyze"}
        if heavy and not self.heavy_gate.acquire(blocking=False):
            return JSONResponse(status_code=429, headers={"Retry-After": "5"}, content={
                "success": False, "error": {
                    "code": "BACKEND_BUSY",
                    "message": "FlowOps is processing another meeting. Retry in a few seconds.",
                    "details": [],
                },
            })
        try:
            return await call_next(request)
        finally:
            if heavy:
                self.heavy_gate.release()
