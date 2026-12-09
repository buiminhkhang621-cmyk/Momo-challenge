from sqlalchemy import func
from sqlalchemy.orm import Session

from datetime import date, datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.models.case import Case
from backend.schemas.approval import ApproveCaseRequest, ApproveTasksRequest
from backend.schemas.case import (
    CaseCreate,
    CasePriority,
    CaseResolveRequest,
    CaseResponse,
    CaseStatus,
    CaseStatusUpdate,
    CaseUpdate,
)
from backend.services import (
    approval_service,
    case_detail_service,
    case_service,
    resolution_service,
    source_service,
    workflow_service,
)
from backend.services.errors import ServiceValidationError

router = APIRouter(prefix="/api/cases", tags=["Cases"])


def _dt(value: Any) -> Optional[str]:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _serialize_case(case: Case) -> dict:
    """Chuyển ORM model Case (id) sang khuôn JSON chuẩn (case_id)."""
    return CaseResponse(
        case_id=case.id,
        title=case.title,
        description=case.description,
        category=case.category,
        priority=CasePriority(str(case.priority).upper()),
        status=CaseStatus(str(case.status).upper()),
        created_at=getattr(case, "created_at", None),
        updated_at=getattr(case, "updated_at", None),
    ).model_dump(mode="json")


def _serialize_source(src: Any) -> dict:
    return {
        "source_id": src.id,
        "case_id": src.case_id,
        "source_type": src.source_type,
        "content": src.content,
        "created_at": _dt(getattr(src, "created_at", None)),
    }


def _serialize_task(task: Any) -> dict:
    return {
        "task_id": task.id,
        "case_id": task.case_id,
        "title": getattr(task, "title", None),
        "description": getattr(task, "description", None),
        "assignee": getattr(task, "assignee", None),
        "due_date": _dt(getattr(task, "due_date", None)),
        "status": getattr(task, "status", None),
        "created_at": _dt(getattr(task, "created_at", None)),
        "updated_at": _dt(getattr(task, "updated_at", None)),
    }


def _serialize_evidence(evi: Any) -> dict:
    file_url = None
    if getattr(evi, "file_path", None):
        file_url = f"/api/evidence/file/{evi.id}"
    elif getattr(evi, "file_url", None):
        file_url = evi.file_url

    return {
        "evidence_id": evi.id,
        "case_id": evi.case_id,
        "task_id": getattr(evi, "task_id", None),
        "uploaded_by": getattr(evi, "uploaded_by", None),
        "note": getattr(evi, "note", None),
        "file_url": file_url,
        "created_at": _dt(getattr(evi, "uploaded_at", None) or getattr(evi, "created_at", None)),
    }


def _serialize_event(evt: Any) -> dict:
    return {
        "event_id": evt.id,
        "case_id": evt.case_id,
        "actor": getattr(evt, "actor", None),
        "action": getattr(evt, "action", None),
        "details": getattr(evt, "details", None),
        "timestamp": _dt(getattr(evt, "timestamp", None)),
    }


def _serialize_resolution(res: Any) -> Optional[dict]:
    if res is None:
        return None
    return {
        "resolution_id": res.id,
        "case_id": res.case_id,
        "resolution_summary": res.summary,
        "verified_by": res.verified_by,
        "verified_at": _dt(getattr(res, "verified_at", None)),
        "approved_customer_reply": getattr(res, "customer_reply_draft", None),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_case(payload: CaseCreate, db: Session = Depends(get_db)):
    try:
        case = case_service.create_case(
            db,
            title=payload.title,
            description=payload.description,
            category=payload.category,
            priority=payload.priority.value,
        )
        created_source = None
        if payload.source is not None:
            created_source = source_service.add_source(
                db,
                case_id=case.id,
                source_type=payload.source.source_type,
                content=payload.source.raw_text,
            )
        db.commit()
        db.refresh(case)
        if created_source is not None:
            db.refresh(created_source)
    except Exception:
        db.rollback()
        raise

    data = _serialize_case(case)
    if created_source is not None:
        data["source"] = _serialize_source(created_source)

    return {
        "success": True,
        "data": data,
        "warnings": [],
    }


@router.get("")
def list_cases(
    case_status: Optional[CaseStatus] = Query(default=None, alias="status"),
    priority: Optional[CasePriority] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Case)
    if case_status is not None:
        query = query.filter(func.upper(Case.status) == case_status.value)
    if priority is not None:
        query = query.filter(func.upper(Case.priority) == priority.value)

    total = query.count()
    cases = (
        query.order_by(Case.created_at.desc(), Case.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    items = [_serialize_case(c) for c in cases]
    return {
        "success": True,
        "data": {
            "items": items,
            "total": total,
        },
        "warnings": [],
    }


@router.post("/approve", status_code=status.HTTP_201_CREATED)
def approve_case(payload: ApproveCaseRequest, db: Session = Depends(get_db)):
    reviewed_case_dict = {
        "title": payload.reviewed_case.title,
        "description": payload.reviewed_case.description,
        "category": payload.reviewed_case.category,
        "priority": payload.reviewed_case.priority.value,
    }
    reviewed_tasks_list = [
        {
            "title": t.title,
            "description": t.description,
            "assignee": t.assignee,
            "due_date": t.due_date,
            "source_excerpt": t.source_excerpt,
        }
        for t in payload.reviewed_tasks
    ]

    try:
        result = approval_service.apply_approved_case(
            db,
            reviewed_case=reviewed_case_dict,
            reviewed_tasks=reviewed_tasks_list,
            source_type=payload.source_type,
            source_content=payload.source_content,
            actor=payload.actor,
        )
        db.commit()
        db.refresh(result["case"])
        db.refresh(result["source"])
        for task in result["tasks"]:
            db.refresh(task)
        for evt in result["events"]:
            db.refresh(evt)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "data": {
            "case": _serialize_case(result["case"]),
            "tasks": [_serialize_task(t) for t in result["tasks"]],
            "source": _serialize_source(result["source"]),
            "source_id": result["source"].id,
            "events": [_serialize_event(e) for e in result["events"]],
        },
        "warnings": [],
    }


@router.post("/{case_id}/tasks/approve", status_code=status.HTTP_201_CREATED)
def approve_tasks(
    case_id: str,
    payload: ApproveTasksRequest,
    db: Session = Depends(get_db),
):
    reviewed_tasks_list = [
        {
            "title": t.title,
            "description": t.description,
            "assignee": t.assignee,
            "due_date": t.due_date,
            "source_excerpt": t.source_excerpt,
        }
        for t in payload.reviewed_tasks
    ]

    try:
        result = approval_service.apply_approved_tasks(
            db,
            case_id=case_id,
            reviewed_tasks=reviewed_tasks_list,
            source_type=payload.source_type,
            source_content=payload.source_content,
            actor=payload.actor,
        )
        db.commit()
        db.refresh(result["case"])
        db.refresh(result["source"])
        for task in result["tasks"]:
            db.refresh(task)
        for evt in result["events"]:
            db.refresh(evt)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "data": {
            "case": _serialize_case(result["case"]),
            "tasks": [_serialize_task(t) for t in result["tasks"]],
            "source": _serialize_source(result["source"]),
            "source_id": result["source"].id,
            "events": [_serialize_event(e) for e in result["events"]],
        },
        "warnings": [],
    }


@router.get("/{case_id}")
def get_case_detail(case_id: str, db: Session = Depends(get_db)):
    detail = case_detail_service.get_case_detail(db, case_id=case_id)
    data = _serialize_case(detail["case"])
    data["tasks"] = [_serialize_task(t) for t in detail["tasks"]]
    data["sources"] = [_serialize_source(s) for s in detail["sources"]]
    data["evidences"] = [_serialize_evidence(e) for e in detail["evidence"]]
    data["events"] = [_serialize_event(ev) for ev in detail["events"]]
    data["resolution"] = _serialize_resolution(detail["resolution"])

    return {
        "success": True,
        "data": data,
        "warnings": [],
    }


@router.patch("/{case_id}")
def update_case(case_id: str, payload: CaseUpdate, db: Session = Depends(get_db)):
    raw_changes = payload.model_dump(exclude_unset=True)
    changes = {
        key: (val.value if isinstance(val, CasePriority) else val)
        for key, val in raw_changes.items()
        if val is not None
    }
    if not changes:
        raise ServiceValidationError("Cần cung cấp ít nhất một trường hợp lệ để cập nhật")

    try:
        case = case_service.update_case(db, case_id, changes=changes)
        db.commit()
        db.refresh(case)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "data": _serialize_case(case),
        "warnings": [],
    }


@router.patch("/{case_id}/status")
def update_case_status(
    case_id: str,
    payload: CaseStatusUpdate,
    db: Session = Depends(get_db),
):
    try:
        case = workflow_service.change_case_status(
            db,
            case_id=case_id,
            target_status=payload.status.value,
            actor=payload.actor,
            closure_confirmed=payload.closure_confirmed,
        )
        db.commit()
        db.refresh(case)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "data": _serialize_case(case),
        "warnings": [],
    }


@router.post("/{case_id}/resolve")
def resolve_case(
    case_id: str,
    payload: CaseResolveRequest,
    db: Session = Depends(get_db),
):
    try:
        result = resolution_service.verify_and_resolve_case(
            db,
            case_id=case_id,
            summary=payload.resolution_summary,
            actor=payload.verified_by,
            customer_reply_draft=payload.approved_customer_reply,
        )
        case = result["case"]
        resolution = result["resolution"]

        if payload.close_case:
            case = workflow_service.change_case_status(
                db,
                case_id=case_id,
                target_status=CaseStatus.CLOSED.value,
                actor=payload.verified_by,
                closure_confirmed=True,
            )

        db.commit()
        db.refresh(case)
        db.refresh(resolution)
    except Exception:
        db.rollback()
        raise

    data = _serialize_case(case)
    data["resolution"] = _serialize_resolution(resolution)
    return {
        "success": True,
        "data": data,
        "warnings": [],
    }