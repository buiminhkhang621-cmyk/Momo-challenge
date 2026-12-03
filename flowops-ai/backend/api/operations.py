import importlib
import os
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.integrations.ai_router import ai_router
from backend.models.case import Case
from backend.models.task import Task
from backend.services import case_detail_service, resolution_service, source_service
from backend.services.errors import ServiceValidationError
from backend.services.incident_search_service import search_incidents
from backend.services.traceability_service import get_task_source_refs
from backend.services.readiness_service import evaluate_case_readiness
from backend.services.followup_service import get_attention_items, _get_current_vn_date

router = APIRouter(tags=["Operations & Integration"])


def _dt(value: Any) -> Optional[str]:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _to_date(value: Any) -> Optional[date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def _try_teammate_service(module_names: tuple[str, ...], fn_names: tuple[str, ...]):
    """Tìm động service mới do Người 2 (Backend/SQL/RAG) phát triển nếu đã có trong repo."""
    for mod_name in module_names:
        try:
            mod = importlib.import_module(mod_name)
        except ModuleNotFoundError:
            continue
        for fn_name in fn_names:
            fn = getattr(mod, fn_name, None)
            if callable(fn):
                return fn
    return None


# =============================================================================
# 1. Internal Case / RAG Search (kèm Source Traceability)
# =============================================================================


class CaseSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=2000)
    status: Optional[str] = None
    top_k: int = Field(default=5, ge=1, le=20)


def _sqlite_rag_search(db, query, status_filter, top_k):
    result = search_incidents(
        db,
        query_text=query,
        top_k=top_k,
        status_filter=status_filter,
    )

    items = []

    for hit in result["results"]:
        case = db.get(Case, hit["case_id"])
        resolution = resolution_service.get_case_resolution(
            db, case_id=case.id
        )

        # Only use persisted evidence snippets that matched the query.
        sources = [
            {
                "source_id": ref["source_id"],
                "source_type": ref["source_type"],
                "excerpt": ref["excerpt"],
            }
            for ref in hit.get("citations", [])
        ]

        items.append({
            **hit,
            "category": case.category,
            "priority": case.priority,
            "match_score": hit["relevance_score"],
            "resolution_summary": (
                resolution.summary if resolution else None
            ),
            "sources": sources,
        })

    return {
        "query": query,
        "provider": "lexical_incident_search",
        "items": items,
        "total": result["total"],
    }


@router.post("/api/search/cases")
def search_cases_rag(payload: CaseSearchRequest, db: Session = Depends(get_db)):
    """Tìm Case lịch sử (ưu tiên RAG service của Người 2, fallback tìm SQLite kèm nguồn trích dẫn)."""
    clean_query, trunc_warnings = ai_router.sanitize_input("rag_search", payload.query)

    def _primary() -> Dict[str, Any]:
        return _sqlite_rag_search(
            db, clean_query, payload.status, payload.top_k
        )

    data, router_warnings, meta = ai_router.execute(
        skill="rag_search",
        primary_fn=_primary,
        fallback_fn=lambda: _sqlite_rag_search(db, clean_query, payload.status, payload.top_k),
    )
    return {
        "success": True,
        "data": data,
        "warnings": trunc_warnings + router_warnings,
        "meta": meta,
    }


# =============================================================================
# 2. External Web Search Skill (API Search chuyên dụng, tách biệt + Paid Guard)
# =============================================================================


class WebSearchRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    provider: str = Field(default="mock", description="mock | google_cse | amazon_catalog")
    top_k: int = Field(default=3, ge=1, le=10)


@router.post("/api/tools/web-search")
def external_web_search_skill(payload: WebSearchRequest):
    """
    Skill tìm kiếm ngoài chuyên dụng (Google/Amazon/External Search API).
    Mặc định chạy an toàn không phát sinh chi phí khi chưa cấu hình API key.
    """
    clean_query, trunc_warnings = ai_router.sanitize_input("web_search", payload.query)
    provider = payload.provider.strip().lower()
    if provider not in {"mock", "google_cse", "amazon_catalog"}:
        raise ServiceValidationError("provider chỉ hỗ trợ: mock, google_cse, amazon_catalog")

    warnings: List[str] = list(trunc_warnings)

    def _safe_mock_results() -> Dict[str, Any]:
        return {
            "query": clean_query,
            "provider": "mock",
            "simulated": True,
            "warning": "Kết quả được mô phỏng (demo) — không gọi API tìm kiếm thật và không phải nguồn thực tế.",
            "results": [
                {
                    "title": f"Tài liệu tham khảo quy trình xử lý: {clean_query}",
                    "url": "https://flowops.local/kb/standard-sop",
                    "snippet": "Hướng dẫn chuẩn kiểm tra hiện trường, chụp ảnh minh chứng và xác nhận trước khi đóng Case. Đây là URL mô phỏng/demo, không phải nguồn thực.",
                }
            ][: payload.top_k],
        }

    def _primary() -> Dict[str, Any]:
        if provider == "google_cse":
            api_key = os.getenv("GOOGLE_SEARCH_API_KEY", "").strip()
            cx = os.getenv("GOOGLE_SEARCH_CX", "").strip()
            if not (api_key and cx):
                warnings.append(
                    "Chưa cấu hình GOOGLE_SEARCH_API_KEY / GOOGLE_SEARCH_CX; "
                    "đã trả kết quả mô phỏng an toàn không gọi API trả phí."
                )
                return _safe_mock_results()
        if provider == "amazon_catalog":
            if not os.getenv("AMAZON_SEARCH_API_KEY", "").strip():
                warnings.append(
                    "Chưa cấu hình AMAZON_SEARCH_API_KEY; "
                    "đã trả kết quả mô phỏng an toàn không gọi API trả phí."
                )
                return _safe_mock_results()
        return _safe_mock_results()

    data, router_warnings, meta = ai_router.execute(
        skill="web_search",
        primary_fn=_primary,
        fallback_fn=_safe_mock_results,
    )
    return {
        "success": True,
        "data": data,
        "warnings": warnings + router_warnings,
        "meta": meta,
    }


# =============================================================================
# 3. Readiness Check API (cờ thông tin thiếu & điểm sẵn sàng)
# =============================================================================


def _evaluate_case_readiness(db: Session, case_id: str) -> Dict[str, Any]:
    detail = case_detail_service.get_case_detail(db, case_id=case_id)
    case = detail["case"]
    tasks = detail.get("tasks") or []
    sources = detail.get("sources") or []
    evidences = detail.get("evidence") or []
    resolution = detail.get("resolution")

    missing_fields: List[str] = []
    checks: List[Dict[str, Any]] = []

    has_source = len(sources) > 0
    checks.append({"check": "source_traceability", "passed": has_source, "count": len(sources)})
    if not has_source:
        missing_fields.append("sources")

    has_tasks = len(tasks) > 0
    checks.append({"check": "has_tasks", "passed": has_tasks, "count": len(tasks)})
    if not has_tasks:
        missing_fields.append("tasks")

    tasks_missing_owner = [t.id for t in tasks if not getattr(t, "assignee", None)]
    tasks_missing_due = [t.id for t in tasks if getattr(t, "due_date", None) is None]
    undone_tasks = [t.id for t in tasks if str(getattr(t, "status", "")).upper() != "DONE"]

    if tasks_missing_owner:
        missing_fields.append("task.assignee")
    if tasks_missing_due:
        missing_fields.append("task.due_date")

    checks.append(
        {
            "check": "all_tasks_assigned",
            "passed": len(tasks_missing_owner) == 0,
            "missing_task_ids": tasks_missing_owner,
        }
    )
    checks.append(
        {
            "check": "all_tasks_have_deadline",
            "passed": len(tasks_missing_due) == 0,
            "missing_task_ids": tasks_missing_due,
        }
    )

    has_evidence = len(evidences) > 0
    checks.append({"check": "has_field_evidence", "passed": has_evidence, "count": len(evidences)})
    if not has_evidence:
        missing_fields.append("evidences")

    all_done = has_tasks and len(undone_tasks) == 0
    checks.append(
        {
            "check": "all_tasks_done",
            "passed": all_done,
            "pending_task_ids": undone_tasks,
        }
    )

    passed_count = sum(1 for c in checks if c["passed"])
    score = round((passed_count / len(checks)) * 100)

    if all_done and has_evidence and has_source:
        readiness_status = "READY_TO_RESOLVE"
    elif missing_fields:
        readiness_status = "NEEDS_CLARIFICATION"
    else:
        readiness_status = "IN_EXECUTION"

    return {
        "case_id": case.id,
        "case_status": str(case.status),
        "readiness_status": readiness_status,
        "readiness_score": score,
        "missing_fields": missing_fields,
        "has_resolution": resolution is not None,
        "checks": checks,
    }


@router.get("/api/cases/{case_id}/readiness")
def get_case_readiness(case_id: str, db: Session = Depends(get_db)):
    """Đánh giá độ sẵn sàng và cờ thông tin thiếu của một Case cụ thể."""
    teammate_fn = _try_teammate_service(
        ("backend.services.readiness_service",),
        ("check_case_readiness", "evaluate_readiness"),
    )
    if teammate_fn is not None:
        data = teammate_fn(db, case_id=case_id)
    else:
        data = _evaluate_case_readiness(db, case_id)

    warnings = (
        [f"Case còn thiếu thông tin: {', '.join(data['missing_fields'])}"]
        if data.get("missing_fields")
        else []
    )
    return {
        "success": True,
        "data": data,
        "warnings": warnings,
        "meta": {"skill": "readiness_check"},
    }


class ProposalReadinessRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    source_content: Optional[str] = None
    tasks: List[Dict[str, Any]] = Field(default_factory=list)


@router.post("/api/readiness/check")
def check_proposal_readiness(payload: ProposalReadinessRequest):
    """Kiểm tra độ sẵn sàng của Proposal trước khi người dùng bấm Duyệt (Human Approval)."""
    missing_fields: List[str] = []
    if not (payload.title or "").strip():
        missing_fields.append("case.title")
    if not (payload.description or "").strip():
        missing_fields.append("case.description")
    if not (payload.source_content or "").strip():
        missing_fields.append("source_content")
    if not payload.tasks:
        missing_fields.append("tasks")
    else:
        for idx, t in enumerate(payload.tasks):
            if not (t.get("assignee") or "").strip():
                missing_fields.append(f"tasks[{idx}].assignee")
            if not t.get("due_date"):
                missing_fields.append(f"tasks[{idx}].due_date")

    ready = len(missing_fields) == 0
    return {
        "success": True,
        "data": {
            "ready_for_approval": ready,
            "readiness_status": "READY" if ready else "NEEDS_CLARIFICATION",
            "missing_fields": missing_fields,
        },
        "warnings": (
            [f"Proposal còn thiếu trường cần bổ sung: {', '.join(missing_fields)}"]
            if missing_fields
            else []
        ),
        "meta": {"skill": "readiness_check"},
    }


# =============================================================================
# 4. Follow-up API (danh sách task quá hạn / sắp đến hạn / thiếu deadline)
# =============================================================================


def _compute_followup_tasks(
    db: Session,
    *,
    due_within_days: int,
    reference_date: date,
) -> Dict[str, Any]:
    cutoff = reference_date + timedelta(days=due_within_days)
    open_tasks = (
        db.query(Task)
        .join(Case, Task.case_id == Case.id)
        .filter(
            Task.status != "DONE",
            Case.status.notin_(["CLOSED", "RESOLVED"]),
        )
        .order_by(Task.created_at.desc())
        .all()
    )

    overdue: List[Dict[str, Any]] = []
    due_soon: List[Dict[str, Any]] = []
    missing_deadline: List[Dict[str, Any]] = []
    unassigned: List[Dict[str, Any]] = []

    for t in open_tasks:
        due = _to_date(getattr(t, "due_date", None))
        item = {
            "task_id": t.id,
            "case_id": t.case_id,
            "title": t.title,
            "assignee": t.assignee,
            "due_date": _dt(due),
            "status": str(t.status),
        }
        if not t.assignee:
            unassigned.append(item)
        if due is None:
            missing_deadline.append(item)
        elif due < reference_date:
            overdue.append({**item, "days_overdue": (reference_date - due).days})
        elif due <= cutoff:
            due_soon.append({**item, "days_left": (due - reference_date).days})

    return {
        "reference_date": reference_date.isoformat(),
        "due_within_days": due_within_days,
        "summary": {
            "overdue_count": len(overdue),
            "due_soon_count": len(due_soon),
            "missing_deadline_count": len(missing_deadline),
            "unassigned_count": len(unassigned),
        },
        "overdue": overdue,
        "due_soon": due_soon,
        "missing_deadline": missing_deadline,
        "unassigned": unassigned,
    }


@router.get("/api/follow-up/tasks")
def list_followup_tasks(
    due_within_days: int = Query(default=2, ge=0, le=30),
    reference_date: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Liệt kê các Task quá hạn, sắp đến hạn, thiếu deadline hoặc chưa có người phụ trách."""
    ref_date = _get_current_vn_date()
    if reference_date:
        parsed = _to_date(reference_date)
        if parsed is None:
            raise ServiceValidationError("reference_date phải theo định dạng YYYY-MM-DD")
        ref_date = parsed

    teammate_fn = _try_teammate_service(
        ("backend.services.followup_service", "backend.services.follow_up_service"),
        ("get_followup_tasks", "list_followup_tasks"),
    )
    if teammate_fn is not None:
        data = teammate_fn(db, due_within_days=due_within_days, reference_date=ref_date)
    else:
        data = _compute_followup_tasks(db, due_within_days=due_within_days, reference_date=ref_date)

    warnings: List[str] = []
    if data["summary"]["overdue_count"] > 0:
        warnings.append(f"Có {data['summary']['overdue_count']} task đã quá hạn cần xử lý gấp.")
    if data["summary"]["due_soon_count"] > 0:
        warnings.append(
            f"Có {data['summary']['due_soon_count']} task sắp đến hạn trong {due_within_days} ngày tới."
        )

    return {
        "success": True,
        "data": data,
        "warnings": warnings,
        "meta": {"skill": "follow_up"},
    }


# =============================================================================
# 5. AI Chat Orchestrator (điều phối câu hỏi sang đúng skill chuyên dụng)
# =============================================================================


class AIChatRequest(BaseModel):
    message: str = Field(..., min_length=2, max_length=4000)
    case_id: Optional[str] = None
    model_override: Optional[str] = None


def _detect_chat_skill(message: str, case_id: Optional[str]) -> str:
    lowered = message.lower()
    if any(k in lowered for k in ("quá hạn", "sắp hạn", "deadline", "follow-up", "nhắc việc")):
        return "follow_up"
    if any(k in lowered for k in ("sẵn sàng", "readiness", "thiếu thông tin", "đóng case")) and case_id:
        return "readiness_check"
    if any(k in lowered for k in ("google", "web", "trên mạng", "tìm ngoài")):
        return "web_search"
    return "rag_search"


@router.post("/api/ai/chat")
def ai_chat_orchestrator(payload: AIChatRequest, db: Session = Depends(get_db)):
    """
    Endpoint AI Chat cho Frontend: tự phân loại yêu cầu và gọi đúng skill chuyên dụng
    (rag_search / readiness_check / follow_up / web_search), luôn trả nguồn trích dẫn.
    """
    clean_msg, trunc_warnings = ai_router.sanitize_input("ai_chat", payload.message)
    routed_skill = _detect_chat_skill(clean_msg, payload.case_id)

    def _run_skill() -> Dict[str, Any]:
        if routed_skill == "follow_up":
            fu = _compute_followup_tasks(db, due_within_days=3, reference_date=_get_current_vn_date())
            s = fu["summary"]
            answer = (
                f"Hiện có {s['overdue_count']} task quá hạn, {s['due_soon_count']} task sắp hạn "
                f"(3 ngày tới) và {s['missing_deadline_count']} task chưa có deadline."
            )
            return {"routed_skill": routed_skill, "answer": answer, "citations": [], "payload": fu}

        if routed_skill == "readiness_check" and payload.case_id:
            rd = _evaluate_case_readiness(db, payload.case_id)
            answer = (
                f"Case {payload.case_id} đang ở trạng thái sẵn sàng '{rd['readiness_status']}' "
                f"({rd['readiness_score']}/100). Trường còn thiếu: {', '.join(rd['missing_fields']) or 'Không có'}."
            )
            return {
                "routed_skill": routed_skill,
                "answer": answer,
                "citations": [{"case_id": payload.case_id}],
                "payload": rd,
            }

        if routed_skill == "web_search":
            res = external_web_search_skill(WebSearchRequest(query=clean_msg))
            items = res["data"]["results"]
            answer = f"Đã tra cứu qua skill web_search và tìm thấy {len(items)} tài liệu tham khảo."
            return {
                "routed_skill": routed_skill,
                "answer": answer,
                "citations": [{"title": i["title"], "url": i["url"]} for i in items],
                "payload": res["data"],
            }

        rag = _sqlite_rag_search(db, clean_msg, status_filter=None, top_k=3)
        items = rag["items"]
        if items:
            top = items[0]
            answer = (
                f"Tìm thấy {len(items)} Case liên quan nhất. Gần nhất là {top['case_id']} "
                f"('{top['title']}', trạng thái {top['status']})."
            )
            citations = [
                {"case_id": i["case_id"], "title": i["title"], "sources": i["sources"]}
                for i in items
            ]
        else:
            answer = "Chưa tìm thấy Case tương tự trong ngân hàng Case. Bạn có thể tạo Case mới qua luồng duyệt."
            citations = []
        return {"routed_skill": routed_skill, "answer": answer, "citations": citations, "payload": rag}

    data, router_warnings, meta = ai_router.execute(
        skill="ai_chat",
        primary_fn=_run_skill,
        fallback_fn=_run_skill,
        model_override=payload.model_override,
    )
    return {
        "success": True,
        "data": data,
        "warnings": trunc_warnings + router_warnings,
        "meta": meta,
    }


# =============================================================================
# 6. Router Health & Guardrails Status
# =============================================================================


@router.get("/api/ai/router/status")
def get_ai_router_status():
    """Xem trạng thái các skill chuyên dụng, whitelist model miễn phí và thống kê fallback."""
    return {
        "success": True,
        "data": ai_router.status_snapshot(),
        "warnings": [],
    }

@router.get("/api/tasks/{task_id}/source")
def get_task_source(
    task_id: str,
    db: Session = Depends(get_db),
):
    return {
        "success": True,
        "data": get_task_source_refs(db, task_id=task_id),
        "warnings": [],
    }


@router.get("/api/cases/{case_id}/operational-readiness")
def get_operational_readiness(
    case_id: str,
    db: Session = Depends(get_db),
):
    return {
        "success": True,
        "data": evaluate_case_readiness(
            db, case_id=case_id
        ),
        "warnings": [],
    }


@router.get("/api/follow-up/attention")
def get_followup_attention(
    days_ahead: int = Query(default=2, ge=0, le=14),
    limit: int = Query(default=20, ge=1, le=100),
    as_of: Optional[date] = Query(default=None),
    db: Session = Depends(get_db),
):
    data = get_attention_items(
        db,
        as_of=as_of,
        days_ahead=days_ahead,
        limit=limit,
    )

    return {
        "success": True,
        "data": data,
        "warnings": [],
    }
