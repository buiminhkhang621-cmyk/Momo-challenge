"""
Workflow service for FlowOps AI.

Thực thi state machine Case và Task theo quy tắc chuyển trạng thái hợp lệ.
Chỉ nhận SQLAlchemy Session từ caller, chỉ flush(), không commit().
Ghi Event cùng transaction với thay đổi trạng thái.
"""

import uuid
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from backend.models.case import Case
from backend.models.task import Task
from backend.models.event import Event
from backend.models.evidence import Evidence
from backend.models.resolution import Resolution
from backend.services.event_service import log_event
from backend.services.errors import (
    NotFoundError,
    ServiceValidationError,
    ConflictError,
)


class InvalidStateTransition(ConflictError):
    """Chuyển trạng thái không hợp lệ theo state machine."""
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _generate_event_id() -> str:
    return f"EVT-{uuid.uuid4().hex}"


# ---- Case state machine ----
ALLOWED_CASE_STATUSES = {"OPEN", "IN_PROGRESS", "PENDING_VERIFICATION", "RESOLVED", "CLOSED"}

CASE_TRANSITIONS = {
    "OPEN": {"IN_PROGRESS"},
    "IN_PROGRESS": {"PENDING_VERIFICATION"},
    "PENDING_VERIFICATION": {"RESOLVED"},
    "RESOLVED": {"CLOSED"},
    "CLOSED": set(),
}

# ---- Task state machine ----
ALLOWED_TASK_STATUSES = {"TODO", "IN_PROGRESS", "DONE"}

TASK_TRANSITIONS = {
    "TODO": {"IN_PROGRESS"},
    "IN_PROGRESS": {"DONE"},
    "DONE": set(),
}


def _validate_case_transition(
    db: Session,
    case: Case,
    target_status: str,
    actor: str,
    closure_confirmed: bool,
) -> None:
    """Validate business rules cho Case state transition."""
    current = case.status

    if target_status not in ALLOWED_CASE_STATUSES:
        raise ServiceValidationError(f"Trạng thái Case không hợp lệ: {target_status}")

    if current == target_status:
        raise InvalidStateTransition(
            f"Case đã ở trạng thái {current}, không chuyển trùng lại"
        )

    allowed_next = CASE_TRANSITIONS.get(current, set())
    if target_status not in allowed_next:
        raise InvalidStateTransition(
            f"Không chuyển Case từ {current} sang {target_status}. "
            f"Cho phép: {sorted(allowed_next)}"
        )

    if target_status == "IN_PROGRESS":
        task_count = db.execute(
            select(func.count(Task.id)).where(Task.case_id == case.id)
        ).scalar_one()
        if task_count == 0:
            raise ServiceValidationError(
                "Không chuyển Case sang IN_PROGRESS khi chưa có Task nào"
            )

    if target_status == "PENDING_VERIFICATION":
        pending_tasks = db.execute(
            select(Task).where(Task.case_id == case.id, Task.status != "DONE")
        ).scalars().all()
        if len(pending_tasks) > 0:
            raise ServiceValidationError(
                "Không chuyển sang PENDING_VERIFICATION khi còn Task chưa DONE"
            )

    if target_status == "RESOLVED":
        evidence_count = db.execute(
            select(func.count(Evidence.id)).where(Evidence.case_id == case.id)
        ).scalar_one()
        if evidence_count == 0:
            raise ServiceValidationError(
                "Không chuyển sang RESOLVED khi chưa có Evidence"
            )

        resolution_count = db.execute(
            select(func.count(Resolution.id)).where(Resolution.case_id == case.id)
        ).scalar_one()
        if resolution_count == 0:
            raise ServiceValidationError(
                "Không chuyển sang RESOLVED khi chưa có Resolution đã xác nhận"
            )

    if target_status == "CLOSED":
        if not closure_confirmed:
            raise ServiceValidationError(
                "Cần closure_confirmed=True để chuyển sang CLOSED"
            )


def _validate_task_transition(
    db: Session,
    task: Task,
    target_status: str,
    actor: str,
) -> None:
    """Validate business rules cho Task state transition."""
    current = task.status

    if target_status not in ALLOWED_TASK_STATUSES:
        raise ServiceValidationError(f"Trạng thái Task không hợp lệ: {target_status}")

    if current == target_status:
        raise InvalidStateTransition(
            f"Task đã ở trạng thái {current}, không chuyển trùng lại"
        )

    allowed_next = TASK_TRANSITIONS.get(current, set())
    if target_status not in allowed_next:
        raise InvalidStateTransition(
            f"Không chuyển Task từ {current} sang {target_status}. "
            f"Cho phép: {sorted(allowed_next)}"
        )

    case = db.get(Case, task.case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={task.case_id}")
    if case.status in ("RESOLVED", "CLOSED"):
        raise ServiceValidationError(
            f"Không sửa Task khi Case đã ở trạng thái {case.status}"
        )
def change_case_status(
    db: Session,
    *,
    case_id: str,
    target_status: str,
    actor: str,
    closure_confirmed: bool = False,
) -> Case:
    """
    Chuyển trạng thái Case theo state machine.

    - Validate actor non-empty.
    - Validate transition rule và điều kiện nghiệp vụ.
    - Ghi Event CASE_STATUS_CHANGED / CASE_RESOLVED / CASE_CLOSED cùng transaction.
    - Chỉ flush(), không commit().
    """
    actor = (actor or "").strip()
    if not actor:
        raise ServiceValidationError("actor là bắt buộc và không được để trống")
    if len(actor) > 120:
        raise ServiceValidationError("actor không được quá 120 ký tự")

    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    old_status = case.status
    _validate_case_transition(db, case, target_status, actor, closure_confirmed)

    case.status = target_status
    case.updated_at = utc_now()
    db.add(case)
    db.flush()

    event_action_map = {
        "IN_PROGRESS": "CASE_STATUS_CHANGED",
        "PENDING_VERIFICATION": "CASE_STATUS_CHANGED",
        "RESOLVED": "CASE_RESOLVED",
        "CLOSED": "CASE_CLOSED",
    }
    action = event_action_map.get(target_status)
    if action:
        event = Event(
            id=_generate_event_id(),
            case_id=case.id,
            actor=actor,
            action=action,
            details={
                "from": old_status,
                "to": target_status,
                "closure_confirmed": closure_confirmed,
            },
        )
        db.add(event)
        db.flush()

    return case


def change_task_status(
    db: Session,
    *,
    task_id: str,
    target_status: str,
    actor: str,
) -> Task:
    """
    Chuyển trạng thái Task theo state machine.

    - Validate actor non-empty.
    - Validate transition rule.
    - Không cho đổi Task khi Case đã RESOLVED/CLOSED.
    - Ghi Event TASK_STATUS_CHANGED cùng transaction.
    - Chỉ flush(), không commit().
    """
    actor = (actor or "").strip()
    if not actor:
        raise ServiceValidationError("actor là bắt buộc và không được để trống")
    if len(actor) > 120:
        raise ServiceValidationError("actor không được quá 120 ký tự")

    task = db.get(Task, task_id)
    if task is None:
        raise NotFoundError(f"Không tìm thấy Task với id={task_id}")

    old_status = task.status
    _validate_task_transition(db, task, target_status, actor)

    task.status = target_status
    task.updated_at = utc_now()
    db.add(task)
    db.flush()

    event = Event(
        id=_generate_event_id(),
        case_id=task.case_id,
        actor=actor,
        action="TASK_STATUS_CHANGED",
        details={
            "task_id": task.id,
            "from": old_status,
            "to": target_status,
        },
    )
    db.add(event)
    db.flush()

    return task


__all__ = [
    "change_case_status",
    "change_task_status",
    "InvalidStateTransition",
]