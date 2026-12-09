import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from backend.db.database import engine
from backend.rate_limit import DemoRateLimitMiddleware
from backend.demo import DemoSafetyMiddleware

from backend.api.ai import router as ai_router
from backend.api.cases import router as cases_router
from backend.api.evidence import router as evidence_router
from backend.api.tasks import router as tasks_router
from backend.api.meetings import router as meetings_router
from backend.api.live_meetings import router as live_meetings_router
from backend.api.operations import router as operations_router
from backend.config import settings
from backend.services.errors import ConflictError, NotFoundError, ServiceValidationError
from backend.services.workflow_service import InvalidStateTransition
from backend.api.analytics import router as analytics_router

logger = logging.getLogger(__name__)

app = FastAPI(title=settings.app_name, version="0.1.0", debug=settings.debug)
app.add_middleware(DemoSafetyMiddleware, demo_mode=settings.demo_mode,
                   max_body_bytes=settings.max_request_bytes)

# Rate limiting must be INNER to CORS so throttled responses include
# Access-Control-Allow-Origin for the Vercel frontend.
app.add_middleware(
    DemoRateLimitMiddleware,
    enabled=settings.rate_limit_enabled or settings.demo_mode,
    general_limit=settings.api_requests_per_minute,
    ai_limit=settings.ai_requests_per_minute,
    live_limit=settings.live_requests_per_minute,
    heavy_concurrency=settings.heavy_request_concurrency,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    details = [
        {
            "field": ".".join(str(loc) for loc in err["loc"] if loc != "body"),
            "issue": err["msg"],
        }
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Dữ liệu đầu vào không hợp lệ",
                "details": details,
            },
        },
    )


@app.exception_handler(ServiceValidationError)
async def service_validation_exception_handler(request: Request, exc: ServiceValidationError):
    return JSONResponse(
        status_code=400,
        content={
            "success": False,
            "error": {
                "code": "VALIDATION_ERROR",
                "message": str(exc),
                "details": [],
            },
        },
    )


@app.exception_handler(NotFoundError)
async def not_found_exception_handler(request: Request, exc: NotFoundError):
    return JSONResponse(
        status_code=404,
        content={
            "success": False,
            "error": {
                "code": "NOT_FOUND",
                "message": str(exc),
                "details": [],
            },
        },
    )


@app.exception_handler(InvalidStateTransition)
async def invalid_state_transition_handler(request: Request, exc: InvalidStateTransition):
    return JSONResponse(
        status_code=400,
        content={
            "success": False,
            "error": {
                "code": "INVALID_STATE_TRANSITION",
                "message": str(exc),
                "details": [],
            },
        },
    )


@app.exception_handler(ConflictError)
async def conflict_exception_handler(request: Request, exc: ConflictError):
    return JSONResponse(
        status_code=409,
        content={
            "success": False,
            "error": {
                "code": "CONFLICT",
                "message": str(exc),
                "details": [],
            },
        },
    )


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled server error (%s)", type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "error": {
                "code": "INTERNAL_SERVER_ERROR",
                "message": "Đã xảy ra lỗi nội bộ máy chủ. Vui lòng thử lại sau.",
                "details": [],
            },
        },
    )


app.include_router(cases_router)
app.include_router(tasks_router)
app.include_router(evidence_router)
app.include_router(ai_router)
app.include_router(meetings_router)
app.include_router(live_meetings_router)
app.include_router(operations_router)
app.include_router(analytics_router)

@app.get("/health")
def health_check():
    return {
        "success": True,
        "data": {"status": "ok", "service": settings.app_name, "demo_mode": settings.demo_mode},
        "warnings": [],
    }

@app.get("/ready", include_in_schema=False)
def readiness_check():
    """Railway readiness: ensure the database is reachable and bootstrapped."""
    try:
        with engine.connect() as connection:
            # Querying cases fails if startup forgot schema bootstrap.
            connection.execute(text("SELECT id FROM cases LIMIT 1"))
    except Exception:
        logger.exception("Database readiness check failed")
        return JSONResponse(status_code=503, content={
            "success": False, "data": {"status": "not_ready"}, "warnings": []
        })
    return {"success": True, "data": {"status": "ready"}, "warnings": []}
