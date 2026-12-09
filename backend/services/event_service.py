"""
Event service for FlowOps AI.

Ghi và đọc lịch sử thao tác (audit trail) trên một Case.
"""

from datetime import datetime
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select
from backend.models.event import Event
from backend.models.case import Case
from backend.services.errors import NotFoundError, ServiceValidationError
import json


def _generate_event_id() -> str:
    import uuid
    return f"EVT-{uuid.uuid4().hex}"


def log_event(
    db: Session,
    *,
    case_id: str,
    actor: str,
    action: str,
    details: Optional[dict] = None,
) -> Event:
    """
    Ghi một Event audit vào Case.

    - Kiểm tra Case tồn tại (NotFoundError).
    - actor và action không được rỗng sau khi trim.
    - details phải là dict hoặc None, JSON serializable.
    - ID dạng EVT-<uuid hex>.
    - Chỉ db.add() + db.flush(), không commit.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    actor = (actor or "").strip()
    if not actor:
        raise ServiceValidationError("actor là bắt buộc và không được để trống")
    if len(actor) > 120:
        raise ServiceValidationError("actor không được quá 120 ký tự")

    action = (action or "").strip()
    if not action:
        raise ServiceValidationError("action là bắt buộc và không được để trống")
    if len(action) > 60:
        raise ServiceValidationError("action không được quá 60 ký tự")

    if details is not None:
        if not isinstance(details, dict):
            raise ServiceValidationError("details phải là dict hoặc None")
        try:
            json.dumps(details)
        except (TypeError, ValueError):
            raise ServiceValidationError("details phải có thể JSON serializable")

    event = Event(
        id=_generate_event_id(),
        case_id=case_id,
        actor=actor,
        action=action,
        details=details,
    )
    db.add(event)
    db.flush()
    return event


def list_case_events(db: Session, *, case_id: str) -> list[Event]:
    """
    Lấy danh sách Event của Case, sắp xếp theo timestamp ASC, id ASC.
    Case không tồn tại -> NotFoundError.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    stmt = select(Event).where(Event.case_id == case_id).order_by(Event.timestamp.asc(), Event.id.asc())
    return list(db.execute(stmt).scalars().all())


__all__ = ["log_event", "list_case_events"]