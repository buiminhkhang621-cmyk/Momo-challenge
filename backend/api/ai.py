import logging
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai.config import get_ai_config
from ai.engine import FlowOpsAIEngine
from backend.db.database import get_db
from backend.integrations.mock_ai import (
    mock_draft_reply,
    mock_extract_case,
    mock_extract_tasks,
)
from backend.schemas.ai import (
    AIDraftReplyProposal,
    AIDraftReplyRequest,
    AIExtractCaseProposal,
    AIExtractCaseRequest,
    AIExtractTasksProposal,
    AIExtractTasksRequest,
    AISimilarCasesRequest,
)
from backend.services import case_detail_service, case_service, resolution_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/ai", tags=["AI"])


def _real_ai_enabled() -> bool:
    """Chỉ bật AI thật khi AI_MODE=gemini và có GEMINI_API_KEY hợp lệ."""
    return get_ai_config().is_gemini_ready


def _engine() -> FlowOpsAIEngine:
    return FlowOpsAIEngine()


def _dt(value: Any) -> Optional[str]:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _friendly_fallback_warning(exc: Exception) -> str:
    """Chuyển lỗi kỹ thuật của LLM thành cảnh báo thân thiện, không lộ chi tiết nội bộ."""
    err_name = type(exc).__name__.lower()
    err_msg = str(exc).lower()

    if isinstance(exc, TimeoutError) or "timeout" in err_name or "timeout" in err_msg:
        return (
            "AI phản hồi quá thời gian chờ (timeout). Hệ thống đã chuyển sang chế độ "
            "dự phòng an toàn; vui lòng kiểm tra kỹ thông tin trước khi duyệt."
        )
    if (
        isinstance(exc, (ValueError, KeyError, TypeError))
        or "validation" in err_name
        or "json" in err_msg
    ):
        return (
            "Dữ liệu AI trả về chưa đúng định dạng chuẩn. Hệ thống đã chuyển sang chế độ "
            "dự phòng an toàn; vui lòng kiểm tra kỹ thông tin trước khi duyệt."
        )
    return (
        "Không thể kết nối dịch vụ AI vào lúc này. Hệ thống đã chuyển sang chế độ "
        "dự phòng an toàn; vui lòng kiểm tra kỹ thông tin trước khi duyệt."
    )


def _load_case_history(db: Session, case_id: str) -> Dict[str, Any]:
    """Đọc chi tiết Case từ DB (chỉ đọc) và chuẩn hóa sang dict cho ai/engine."""
    detail = case_detail_service.get_case_detail(db, case_id=case_id)
    case = detail["case"]
    res = detail.get("resolution")

    case_dict = {
        "case_id": case.id,
        "id": case.id,
        "title": case.title,
        "description": case.description,
        "category": case.category,
        "priority": str(case.priority),
        "status": str(case.status),
        "created_at": _dt(getattr(case, "created_at", None)),
        "updated_at": _dt(getattr(case, "updated_at", None)),
    }

    tasks_list = [
        {
            "task_id": t.id,
            "id": t.id,
            "case_id": t.case_id,
            "title": getattr(t, "title", None),
            "description": getattr(t, "description", None),
            "assignee": getattr(t, "assignee", None),
            "due_date": _dt(getattr(t, "due_date", None)),
            "status": str(getattr(t, "status", "")),
            "created_at": _dt(getattr(t, "created_at", None)),
            "updated_at": _dt(getattr(t, "updated_at", None)),
        }
        for t in (detail.get("tasks") or [])
    ]

    resolution_dict: Dict[str, Any] = {}
    if res is not None:
        resolution_dict = {
            "resolution_id": res.id,
            "id": res.id,
            "case_id": res.case_id,
            "summary": res.summary,
            "resolution_summary": res.summary,
            "verified_by": res.verified_by,
            "verified_at": _dt(getattr(res, "verified_at", None)),
            "customer_reply_draft": getattr(res, "customer_reply_draft", None),
        }

    verified = bool(resolution_dict.get("verified_by"))
    evidences_list = [
        {
            "evidence_id": e.id,
            "note": getattr(e, "note", None),
            "file_url": getattr(e, "file_url", None) or getattr(e, "file_path", None),
            "verified": verified,
        }
        for e in (detail.get("evidence") or [])
    ]

    return {
        "case": case_dict,
        "tasks": tasks_list,
        "evidences": evidences_list,
        "resolution": resolution_dict,
    }


def _load_closed_cases(db: Session) -> List[Dict[str, Any]]:
    """Lấy các Case RESOLVED/CLOSED từ DB phục vụ tìm Case tương tự."""
    resolved = case_service.list_cases(db, status="RESOLVED", limit=100)
    closed = case_service.list_cases(db, status="CLOSED", limit=100)

    items: List[Dict[str, Any]] = []
    for c in resolved + closed:
        res = resolution_service.get_case_resolution(db, case_id=c.id)
        items.append(
            {
                "case_id": c.id,
                "title": c.title,
                "description": c.description,
                "category": c.category,
                "status": str(c.status),
                "resolution_summary": res.summary if res is not None else "",
            }
        )
    return items


@router.post("/extract-case")
def extract_case_proposal(payload: AIExtractCaseRequest):
    if not _real_ai_enabled():
        proposal = mock_extract_case(
            source_type=payload.source_type,
            raw_text=payload.raw_text,
        )
        return {
            "success": True,
            "data": proposal.model_dump(mode="json"),
            "warnings": proposal.warnings,
            "meta": {"mode": "mock"},
        }

    try:
        out = _engine().propose_case_for_backend(
            payload.source_type,
            payload.raw_text,
            reference_date=date.today(),
        )
        proposal = AIExtractCaseProposal.model_validate(out["proposal"])
        return {
            "success": True,
            "data": proposal.model_dump(mode="json"),
            "warnings": proposal.warnings,
            "meta": out["meta"],
        }
    except Exception as exc:
        logger.warning("AI extract-case fallback triggered: %s", type(exc).__name__)
        fallback = mock_extract_case(
            source_type=payload.source_type,
            raw_text=payload.raw_text,
        )
        warning_msg = _friendly_fallback_warning(exc)
        warnings = [warning_msg, *fallback.warnings]
        data = fallback.model_dump(mode="json")
        data["warnings"] = warnings
        return {
            "success": True,
            "data": data,
            "warnings": warnings,
            "meta": {"mode": "fallback", "reason": type(exc).__name__},
        }


@router.post("/extract-tasks")
def extract_tasks_proposal(payload: AIExtractTasksRequest):
    if not _real_ai_enabled():
        proposal = mock_extract_tasks(
            case_id=payload.case_id,
            source_type=payload.source_type,
            raw_text=payload.raw_text,
        )
        return {
            "success": True,
            "data": proposal.model_dump(mode="json"),
            "warnings": proposal.warnings,
            "meta": {"mode": "mock"},
        }

    try:
        out = _engine().propose_tasks_for_backend(
            payload.case_id,
            payload.source_type,
            payload.raw_text,
            reference_date=date.today(),
        )
        proposal = AIExtractTasksProposal.model_validate(out["proposal"])
        return {
            "success": True,
            "data": proposal.model_dump(mode="json"),
            "warnings": proposal.warnings,
            "meta": out["meta"],
        }
    except Exception as exc:
        logger.warning("AI extract-tasks fallback triggered: %s", type(exc).__name__)
        fallback = mock_extract_tasks(
            case_id=payload.case_id,
            source_type=payload.source_type,
            raw_text=payload.raw_text,
        )
        warning_msg = _friendly_fallback_warning(exc)
        warnings = [warning_msg, *fallback.warnings]
        data = fallback.model_dump(mode="json")
        data["warnings"] = warnings
        return {
            "success": True,
            "data": data,
            "warnings": warnings,
            "meta": {"mode": "fallback", "reason": type(exc).__name__},
        }


@router.post("/draft-reply")
def draft_reply_proposal(
    payload: AIDraftReplyRequest,
    db: Session = Depends(get_db),
):
    if not _real_ai_enabled():
        proposal = mock_draft_reply(case_id=payload.case_id)
        return {
            "success": True,
            "data": proposal.model_dump(mode="json"),
            "warnings": [],
            "meta": {"mode": "mock"},
        }

    history = _load_case_history(db, payload.case_id)
    try:
        out = _engine().propose_draft_reply_for_backend(history)
        proposal = AIDraftReplyProposal.model_validate(out["proposal"])
        return {
            "success": True,
            "data": proposal.model_dump(mode="json"),
            "warnings": out["warnings"],
            "meta": out["meta"],
        }
    except Exception as exc:
        logger.warning("AI draft-reply fallback triggered: %s", type(exc).__name__)
        fallback = mock_draft_reply(case_id=payload.case_id)
        warning_msg = _friendly_fallback_warning(exc)
        return {
            "success": True,
            "data": fallback.model_dump(mode="json"),
            "warnings": [warning_msg],
            "meta": {"mode": "fallback", "reason": type(exc).__name__},
        }


@router.post("/similar-cases")
def find_similar_cases_proposal(
    payload: AISimilarCasesRequest,
    db: Session = Depends(get_db),
):
    if not _real_ai_enabled():
        return {
            "success": True,
            "data": {
                "query_text": payload.query_text,
                "similar_cases": [],
            },
            "warnings": ["Chế độ Mock AI: Chưa có embeddings vector thực tế"],
            "meta": {"mode": "mock"},
        }

    closed_cases = _load_closed_cases(db)
    try:
        out = _engine().propose_similar_cases_for_backend(
            payload.query_text,
            closed_cases,
        )
        return {"success": True, **out}
    except Exception as exc:
        logger.warning("AI similar-cases fallback triggered: %s", type(exc).__name__)
        warning_msg = _friendly_fallback_warning(exc)
        return {
            "success": True,
            "data": {
                "query_text": payload.query_text,
                "similar_cases": [],
            },
            "warnings": [warning_msg],
            "meta": {"mode": "fallback", "reason": type(exc).__name__},
        }


class MatchTaskRequest(BaseModel):
    case_id: str = Field(..., min_length=1)
    update_text: str = Field(..., min_length=5)


class AnalyzeFieldRequest(BaseModel):
    case_id: str = Field(..., min_length=1)
    task_id: Optional[str] = None
    note: str = Field(..., min_length=5)
    has_image_evidence: bool = False


@router.post("/match-task")
def match_task(
    payload: MatchTaskRequest,
    db: Session = Depends(get_db),
):
    history = _load_case_history(db, payload.case_id)
    try:
        result = _engine().match_existing_task(
            payload.update_text,
            history["tasks"],
            reference_date=date.today(),
        )
        return {
            "success": True,
            "data": result,
            "warnings": result.get("warnings", []),
            "meta": {"mode": get_ai_config().mode},
        }
    except Exception as exc:
        logger.warning("AI match-task fallback triggered: %s", type(exc).__name__)
        warning_msg = _friendly_fallback_warning(exc)
        return {
            "success": True,
            "data": {
                "action": "CREATE",
                "target_task_id": None,
                "confidence": 0.0,
                "reason": warning_msg,
                "warnings": [warning_msg],
            },
            "warnings": [warning_msg],
            "meta": {"mode": "fallback", "reason": type(exc).__name__},
        }


@router.post("/analyze-field")
def analyze_field(payload: AnalyzeFieldRequest):
    try:
        result = _engine().analyze_field_update(
            payload.note,
            payload.case_id,
            payload.task_id,
            payload.has_image_evidence,
        )
        return {
            "success": True,
            "data": result,
            "warnings": result.get("warnings", []),
            "meta": {"mode": get_ai_config().mode},
        }
    except Exception as exc:
        logger.warning("AI analyze-field fallback triggered: %s", type(exc).__name__)
        warning_msg = _friendly_fallback_warning(exc)
        warnings = [warning_msg]
        if not payload.has_image_evidence:
            warnings.append("Chưa có ảnh minh chứng hiện trường đính kèm.")
        return {
            "success": True,
            "data": {
                "case_id": payload.case_id,
                "task_id": payload.task_id,
                "summary": payload.note[:200],
                "has_image_evidence": payload.has_image_evidence,
                "needs_more_evidence": not payload.has_image_evidence,
                "warnings": warnings,
            },
            "warnings": warnings,
            "meta": {"mode": "fallback", "reason": type(exc).__name__},
        }