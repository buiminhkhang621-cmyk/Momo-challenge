"""
Task service layer for FlowOps AI.

Quy ước:
- Nhận SQLAlchemy Session từ caller, không tự tạo global session.
- Chỉ db.add(...) và db.flush(), không tự db.commit().
- Tạo ID bằng uuid.uuid4().hex với prefix TASK-.
- Không cho sửa case_id, id, status trực tiếp.
"""

import uuid
from datetime import date
from typing import Optional
from sqlalchemy.orm import Session
from backend.models.task import Task
from backend.models.case import Case
from backend.services.errors import ServiceValidationError, NotFoundError

UPDATE_ALLOWED_FIELDS = {"title", "description", "assignee", "due_date"}
UPDATE_FORBIDDEN_FIELDS = {"id", "case_id", "status", "created_at", "updated_at"}


def _generate_task_id() -> str:
    return f"TASK-{uuid.uuid4().hex}"


def create_task(
    db: Session,
    *,
    case_id: str,
    title: str,
    description: Optional[str] = None,
    assignee: Optional[str] = None,
    due_date: Optional[date] = None,
) -> Task:
    """
    Tạo Task mới thuộc Case. Kiểm tra Case tồn tại trước khi tạo.

    Trả về ORM entity Task (chưa commit, caller quản lý transaction).
    """
    # Kiểm tra Case tồn tại
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    title = (title or "").strip()
    if not title:
        raise ServiceValidationError("title là bắt buộc và không được để trống")
    if len(title) > 250:
        raise ServiceValidationError("title không được quá 250 ký tự")

    if description is not None:
        description = description.strip()
        if len(description) == 0:
            description = None

    if assignee is not None:
        assignee = assignee.strip()
        if len(assignee) == 0:
            assignee = None
    if assignee is not None and len(assignee) > 120:
        raise ServiceValidationError("assignee không được quá 120 ký tự")

    task = Task(
        id=_generate_task_id(),
        case_id=case_id,
        title=title,
        description=description,
        assignee=assignee,
        due_date=due_date,
        status="TODO",
    )
    db.add(task)
    db.flush()
    return task


def get_task(db: Session, task_id: str) -> Task | None:
    """Lấy Task theo ID. Trả về None nếu không tìm thấy."""
    return db.get(Task, task_id)


def list_tasks(
    db: Session,
    *,
    case_id: str,
    limit: int = 50,
    offset: int = 0,
) -> list[Task]:
    """
    Lấy danh sách Task thuộc Case.
    Nếu Case không tồn tại → NotFoundError.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    if limit < 1:
        limit = 1
    if limit > 100:
        limit = 100
    if offset < 0:
        offset = 0

    return (
        db.query(Task)
        .filter(Task.case_id == case_id)
        .order_by(Task.created_at.desc(), Task.id.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def update_task(db: Session, task_id: str, *, changes: dict) -> Task:
    """
    Cập nhật trường được phép của Task.

    Chỉ allow: title, description, assignee, due_date.
    Từ chối: id, case_id, status, created_at, updated_at.
    """
    task = db.get(Task, task_id)
    if task is None:
        raise NotFoundError(f"Không tìm thấy Task với id={task_id}")

    for key, value in changes.items():
        if key in UPDATE_FORBIDDEN_FIELDS:
            raise ServiceValidationError(f"Không được sửa trường '{key}' trực tiếp")
        if key not in UPDATE_ALLOWED_FIELDS:
            raise ServiceValidationError(f"Trường '{key}' không được phép cập nhật")

        if key == "title":
            value = str(value).strip()
            if not value:
                raise ServiceValidationError("title không được để trống")
            if len(value) > 250:
                raise ServiceValidationError("title không được quá 250 ký tự")
        elif key == "description":
            if value is not None:
                value = str(value).strip()
                if len(value) == 0:
                    value = None
        elif key == "assignee":
            if value is not None:
                value = str(value).strip()
                if len(value) == 0:
                    value = None
                elif len(value) > 120:
                    raise ServiceValidationError("assignee không được quá 120 ký tự")
        elif key == "due_date":
            if value is not None and not isinstance(value, date):
                raise ServiceValidationError("due_date phải là datetime.date hoặc None")

        setattr(task, key, value)

    db.flush()
    return task


__all__ = [
    "create_task",
    "get_task",
    "list_tasks",
    "update_task",
]