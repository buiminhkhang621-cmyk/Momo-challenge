from datetime import date, datetime
from typing import Any, Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.models.task import Task
from backend.schemas.task import (
    TaskCreate,
    TaskResponse,
    TaskStatus,
    TaskStatusUpdate,
    TaskUpdate,
)
from backend.services import case_service, event_service, task_service, workflow_service
from backend.services.errors import NotFoundError, ServiceValidationError

router = APIRouter(prefix="/api/tasks", tags=["Tasks"])


def _dt(value: Any) -> Optional[str]:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


def _serialize_task(task: Task) -> dict:
    return TaskResponse(
        task_id=task.id,
        case_id=task.case_id,
        title=task.title,
        description=task.description,
        assignee=task.assignee,
        due_date=task.due_date,
        status=TaskStatus(str(task.status).upper()),
        created_at=task.created_at,
        updated_at=task.updated_at,
    ).model_dump(mode="json")


@router.post("", status_code=status.HTTP_201_CREATED)
def create_manual_task(payload: TaskCreate, db: Session = Depends(get_db)):
    try:
        task = task_service.create_task(
            db,
            case_id=payload.case_id,
            title=payload.title,
            description=payload.description,
            assignee=payload.assignee,
            due_date=payload.due_date,
        )
        event_service.log_event(
            db,
            case_id=payload.case_id,
            actor=payload.assignee or "System",
            action="TASK_CREATED",
            details={"task_id": task.id, "title": task.title},
        )
        db.commit()
        db.refresh(task)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "data": _serialize_task(task),
        "warnings": [],
    }


@router.get("")
def list_tasks(
    case_id: Optional[str] = Query(default=None),
    task_status: Optional[TaskStatus] = Query(default=None, alias="status"),
    assignee: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    query = db.query(Task)
    if case_id is not None:
        case = case_service.get_case(db, case_id)
        if case is None:
            raise NotFoundError(f"Không tìm thấy Case với id={case_id}")
        query = query.filter(Task.case_id == case_id)

    if task_status is not None:
        query = query.filter(Task.status == task_status.value)
    if assignee is not None:
        query = query.filter(Task.assignee == assignee)

    total=query.count()
    tasks = query.order_by(Task.created_at.desc(), Task.id.desc()).offset(offset).limit(limit).all()
    items = [_serialize_task(t) for t in tasks]
    return {
        "success": True,
        "data": {
            "items": items,
            "total": len(items),
        },
        "warnings": [],
    }


@router.patch("/{task_id}")
def update_task_fields(
    task_id: str,
    payload: TaskUpdate,
    db: Session = Depends(get_db),
):
    raw_changes = payload.model_dump(exclude_unset=True)
    changes = {k: v for k, v in raw_changes.items() if v is not None}
    if not changes:
        raise ServiceValidationError("Cần cung cấp ít nhất một trường hợp lệ để cập nhật")

    try:
        task = task_service.update_task(db, task_id, changes=changes)
        db.commit()
        db.refresh(task)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "data": _serialize_task(task),
        "warnings": [],
    }


@router.patch("/{task_id}/status")
def update_task_status(
    task_id: str,
    payload: TaskStatusUpdate,
    db: Session = Depends(get_db),
):
    try:
        task = workflow_service.change_task_status(
            db,
            task_id=task_id,
            target_status=payload.status.value,
            actor=payload.actor,
        )
        db.commit()
        db.refresh(task)
    except Exception:
        db.rollback()
        raise

    return {
        "success": True,
        "data": _serialize_task(task),
        "warnings": [],
    }
