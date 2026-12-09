"""Case service layer for FlowOps AI.

Case CRUD, status management, and validation.

Ownership: Backend Team (Case CRUD, status management, validation).
Transaction invariant: receives SQLAlchemy Session from caller, does not create a
global session; only db.add() and db.flush(), no self commit(); ID generated as
uuid.uuid4().hex with prefix CASE-; status is not set directly (D4 workflow_service
owns state transitions and events).
"""


import uuid
from sqlalchemy.orm import Session
from backend.models.case import Case
from backend.services.errors import ServiceValidationError, NotFoundError


ALLOWED_PRIORITY = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
ALLOWED_STATUS = {"OPEN", "IN_PROGRESS", "PENDING_VERIFICATION", "RESOLVED", "CLOSED"}

UPDATE_ALLOWED_FIELDS = {"title", "description", "category", "priority"}
UPDATE_FORBIDDEN_FIELDS = {"id", "case_id", "status", "created_at", "updated_at"}


def _generate_case_id() -> str:
    return f"CASE-{uuid.uuid4().hex}"


def _validate_case_input(title: str, description: str, category: str, priority: str) -> None:
    """Validate required fields, length, and enum values."""
    title = (title or "").strip()
    description = (description or "").strip()
    category = (category or "GENERAL").strip()
    priority = (priority or "MEDIUM").strip().upper()

    if not title:
        raise ServiceValidationError("title là bắt buộc và không được để trống")
    if not description:
        raise ServiceValidationError("description là bắt buộc và không được để trống")
    if len(title) > 250:
        raise ServiceValidationError("title không được quá 250 ký tự")
    if len(category) > 80:
        raise ServiceValidationError("category không được quá 80 ký tự")
    if priority not in ALLOWED_PRIORITY:
        raise ServiceValidationError(
            f"priority không hợp lệ: {priority}. Phải là một trong {sorted(ALLOWED_PRIORITY)}"
        )


def create_case(
    db: Session,
    *,
    title: str,
    description: str,
    category: str = "GENERAL",
    priority: str = "MEDIUM",
) -> Case:
    """
    Tạo Case mới với dữ liệu đã được người dùng duyệt.

    Trả về ORM entity Case (chưa commit, caller quản lý transaction).
    """
    _validate_case_input(title, description, category, priority)

    case = Case(
        id=_generate_case_id(),
        title=title.strip(),
        description=description.strip(),
        category=category.strip(),
        priority=priority.strip().upper(),
        status="OPEN",
    )
    db.add(case)
    db.flush()
    return case


def get_case(db: Session, case_id: str) -> Case | None:
    """Lấy Case theo ID. Trả về None nếu không tìm thấy."""
    return db.get(Case, case_id)


def list_cases(
    db: Session,
    *,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[Case]:
    """
    Lấy danh sách Case, sắp xếp theo created_at desc, id desc.
    """
    if limit < 1:
        limit = 1
    if limit > 100:
        limit = 100
    if offset < 0:
        offset = 0

    query = db.query(Case)
    if status is not None:
        query = query.filter(Case.status == status)

    return query.order_by(Case.created_at.desc(), Case.id.desc()).offset(offset).limit(limit).all()


def update_case(db: Session, case_id: str, *, changes: dict) -> Case:
    """
    Cập nhật trường được phép của Case.

    Chỉ allow: title, description, category, priority.
    Từ chối: id, status, created_at, updated_at.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    for key, value in changes.items():
        if key in UPDATE_FORBIDDEN_FIELDS:
            raise ServiceValidationError(f"Không được sửa trường '{key}' trực tiếp")
        if key not in UPDATE_ALLOWED_FIELDS:
            raise ServiceValidationError(f"Trường '{key}' không được phép cập nhật")

        if key == "priority":
            value = str(value).strip().upper()
            if value not in ALLOWED_PRIORITY:
                raise ServiceValidationError(
                    f"priority không hợp lệ: {value}. Phải là một trong {sorted(ALLOWED_PRIORITY)}"
                )
        elif key == "category":
            value = str(value).strip()
            if len(value) > 80:
                raise ServiceValidationError("category không được quá 80 ký tự")
        elif key in ("title", "description"):
            value = str(value).strip()
            if key == "title" and not value:
                raise ServiceValidationError("title không được để trống")
            if key == "description" and not value:
                raise ServiceValidationError("description không được để trống")
            if key == "title" and len(value) > 250:
                raise ServiceValidationError("title không được quá 250 ký tự")

        setattr(case, key, value)

    db.flush()
    return case


__all__ = [
    "create_case",
    "get_case",
    "list_cases",
    "update_case",
]