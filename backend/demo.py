"""Server-side boundaries for the single-worker portfolio demo."""
from starlette.responses import JSONResponse


# Explicitly read-only operations, despite using POST for structured inputs.
DEMO_POST_ROUTES = frozenset({
    "/api/search/cases", "/api/readiness/check", "/api/meetings/analyze",
    "/api/meetings/classify-tasks", "/api/ai/chat", "/api/ai/extract-case",
    "/api/ai/extract-tasks", "/api/ai/draft-reply", "/api/ai/similar-cases",
    "/api/ai/match-task", "/api/ai/analyze-field",
})


class DemoSafetyMiddleware:
    def __init__(self, app, *, demo_mode=False, max_body_bytes=28 * 1024 * 1024):
        self.app = app
        self.demo_mode = demo_mode
        self.max_body_bytes = min(max_body_bytes, 256 * 1024) if demo_mode else max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        method, path = scope["method"], scope["path"].rstrip("/")
        if self.demo_mode and method not in {"GET", "HEAD", "OPTIONS"}:
            if method != "POST" or path not in DEMO_POST_ROUTES:
                response = JSONResponse(status_code=403, content={
                    "success": False, "error": {"code": "DEMO_READ_ONLY",
                    "message": "This demo is read-only. Run FlowOps locally to save changes or upload audio.",
                    "details": []},
                })
                return await response(scope, receive, send)

        # Bound actual bytes before multipart parsing, including chunked uploads.
        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > self.max_body_bytes:
                response = JSONResponse(status_code=413, content={
                    "success": False, "error": {"code": "REQUEST_TOO_LARGE",
                    "message": "Request exceeds the server upload limit.", "details": []},
                })
                return await response(scope, receive, send)
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        delivered = False

        async def bounded_receive():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        await self.app(scope, bounded_receive, send)
