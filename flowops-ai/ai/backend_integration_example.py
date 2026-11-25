"""MAU thay the noi dung backend/api/ai.py de noi AI that vao backend (danh cho Member B).

KHONG nam trong package chay cua ai/ - chi la file tham khao. Cach dung:
  1. Mo backend/api/ai.py hien tai (dang goi mock_ai).
  2. Chep logic cac endpoint ben duoi vao (hoac thay ca file), sua 2 cho danh dau TODO(Member B).
  3. Chay lai 149 test backend: khi khong co GEMINI_API_KEY (hoac AI_MODE != gemini) route van tra mock,
     meta.mode == "mock" nen test_17 khong bi anh huong.

Nguyen tac: AI chi de xuat. Moi endpoint o day KHONG ghi DB.
"""
from datetime import date
from typing import Any, Dict, List

from fastapi import APIRouter
from pydantic import BaseModel, Field

from ai.config import get_ai_config
from ai.engine import FlowOpsAIEngine
from backend.integrations.mock_ai import mock_draft_reply, mock_extract_case, mock_extract_tasks
from backend.schemas.ai import (
    AIDraftReplyProposal, AIDraftReplyRequest, AIExtractCaseProposal, AIExtractCaseRequest,
    AIExtractTasksProposal, AIExtractTasksRequest, AISimilarCasesRequest,
)

router = APIRouter(prefix="/api/ai", tags=["AI"])


def _real_ai_enabled() -> bool:
    """True chi khi AI_MODE=gemini va co GEMINI_API_KEY that (xem ai/config.py)."""
    return get_ai_config().is_gemini_ready


def _engine() -> FlowOpsAIEngine:
    return FlowOpsAIEngine()


@router.post("/extract-case")
def extract_case_proposal(payload: AIExtractCaseRequest):
    if not _real_ai_enabled():
        proposal = mock_extract_case(source_type=payload.source_type, raw_text=payload.raw_text)
        return {"success": True, "data": proposal.model_dump(mode="json"),
                "warnings": proposal.warnings, "meta": {"mode": "mock"}}
    out = _engine().propose_case_for_backend(payload.source_type, payload.raw_text, reference_date=date.today())
    proposal = AIExtractCaseProposal.model_validate(out["proposal"])  # kiem tra dung schema backend
    return {"success": True, "data": proposal.model_dump(mode="json"),
            "warnings": proposal.warnings, "meta": out["meta"]}


@router.post("/extract-tasks")
def extract_tasks_proposal(payload: AIExtractTasksRequest):
    if not _real_ai_enabled():
        proposal = mock_extract_tasks(case_id=payload.case_id, source_type=payload.source_type, raw_text=payload.raw_text)
        return {"success": True, "data": proposal.model_dump(mode="json"),
                "warnings": proposal.warnings, "meta": {"mode": "mock"}}
    out = _engine().propose_tasks_for_backend(payload.case_id, payload.source_type, payload.raw_text,
                                              reference_date=date.today())
    proposal = AIExtractTasksProposal.model_validate(out["proposal"])
    return {"success": True, "data": proposal.model_dump(mode="json"),
            "warnings": proposal.warnings, "meta": out["meta"]}


# ---------------------------------------------------------------- lay lich su Case tu DB (chi doc)
def _plain(obj: Any) -> Any:
    if obj is None or isinstance(obj, (str, int, float, bool, dict, list)):
        return obj
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if hasattr(obj, "__table__"):  # SQLAlchemy model
        return {c.name: (getattr(obj, c.name).value if hasattr(getattr(obj, c.name), "value") else getattr(obj, c.name))
                for c in obj.__table__.columns}
    return str(obj)


def _load_case_history(case_id: str) -> Dict[str, Any]:
    """Chuyen chi tiet Case thanh dict ma ai/ hieu: {case, tasks, evidences, resolution}.

    TODO(Member B): sua 2 import duoi day cho dung ten that trong repo (mo backend/api/cases.py de xem cach
    lay db session va goi get_case_detail). Day la chi doc, khong commit.
    """
    from backend.db.session import SessionLocal  # TODO(Member B): doi neu ten khac
    from backend.services.case_detail_service import get_case_detail  # TODO(Member B): kiem tra chu ky ham

    db = SessionLocal()
    try:
        detail = _plain(get_case_detail(db, case_id=case_id))
    finally:
        db.close()
    resolution = detail.get("resolution") or {}
    verified = bool(resolution.get("verified_by"))  # /resolve da xac minh bang chung -> danh dau verified
    evidences = [{"note": e.get("note"), "file_url": e.get("file_url"), "verified": verified}
                 for e in (detail.get("evidences") or [])]
    return {"case": detail.get("case") or {}, "tasks": detail.get("tasks") or [],
            "evidences": evidences, "resolution": resolution}


@router.post("/draft-reply")
def draft_reply_proposal(payload: AIDraftReplyRequest):
    if not _real_ai_enabled():
        proposal = mock_draft_reply(case_id=payload.case_id)
        return {"success": True, "data": proposal.model_dump(mode="json"), "warnings": [], "meta": {"mode": "mock"}}
    out = _engine().propose_draft_reply_for_backend(_load_case_history(payload.case_id))
    proposal = AIDraftReplyProposal.model_validate(out["proposal"])
    return {"success": True, "data": proposal.model_dump(mode="json"), "warnings": out["warnings"], "meta": out["meta"]}


def _load_closed_cases() -> List[Dict[str, Any]]:
    """TODO(Member B): tra ve cac Case RESOLVED/CLOSED dang [{case_id,title,description,category,resolution_summary}]."""
    return []


@router.post("/similar-cases")
def find_similar_cases_proposal(payload: AISimilarCasesRequest):
    if not _real_ai_enabled():
        return {"success": True, "data": {"query_text": payload.query_text, "similar_cases": []},
                "warnings": ["Chế độ Mock AI: Chưa có embeddings vector thực tế"], "meta": {"mode": "mock"}}
    out = _engine().propose_similar_cases_for_backend(payload.query_text, _load_closed_cases())
    return {"success": True, **out}


# ---------------------------------------------------------------- 2 endpoint mo rong (P1, tuy chon)
class MatchTaskRequest(BaseModel):
    case_id: str = Field(..., min_length=1)
    update_text: str = Field(..., min_length=5)


class AnalyzeFieldRequest(BaseModel):
    case_id: str = Field(..., min_length=1)
    task_id: str | None = None
    note: str = Field(..., min_length=5)
    has_image_evidence: bool = False


@router.post("/match-task")
def match_task(payload: MatchTaskRequest):
    history = _load_case_history(payload.case_id)
    result = _engine().match_existing_task(payload.update_text, history["tasks"], reference_date=date.today())
    return {"success": True, "data": result, "warnings": result["warnings"], "meta": {"mode": get_ai_config().mode}}


@router.post("/analyze-field")
def analyze_field(payload: AnalyzeFieldRequest):
    result = _engine().analyze_field_update(payload.note, payload.case_id, payload.task_id, payload.has_image_evidence)
    return {"success": True, "data": result, "warnings": result["warnings"], "meta": {"mode": get_ai_config().mode}}
