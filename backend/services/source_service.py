"""
Source service for FlowOps AI.

Lưu trữ và truy xuất nguồn thông tin (complaint, chat, transcript, ...)
được gắn vào một Case. Nội dung được bảo toàn nguyên bản.
"""

from sqlalchemy.orm import Session
from sqlalchemy import select
from backend.models.source import Source
from backend.models.case import Case
from backend.services.errors import NotFoundError, ServiceValidationError

ALLOWED_SOURCE_TYPES = {"COMPLAINT", "CHAT", "MEETING", "FIELD_NOTE", "OTHER"}


def _generate_source_id() -> str:
    import uuid
    return f"SRC-{uuid.uuid4().hex}"


def add_source(
    db: Session,
    *,
    case_id: str,
    source_type: str,
    content: str,
) -> Source:
    """
    Thêm Source vào Case.

    - Kiểm tra Case tồn tại (NotFoundError nếu không).
    - source_type phải thuộc danh sách enum.
    - content không được rỗng sau khi trim.
    - ID dạng SRC-<uuid hex>.
    - Chỉ db.add() + db.flush(), không commit.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    source_type = str(source_type).strip().upper()
    if source_type not in ALLOWED_SOURCE_TYPES:
        raise ServiceValidationError(
            f"source_type không hợp lệ: {source_type}. Phải là một trong {sorted(ALLOWED_SOURCE_TYPES)}"
        )

    content = (content or "").strip()
    if not content:
        raise ServiceValidationError("content là bắt buộc và không được để trống")

    source = Source(
        id=_generate_source_id(),
        case_id=case_id,
        source_type=source_type,
        content=content,
    )
    db.add(source)
    db.flush()
    return source


def list_sources(db: Session, *, case_id: str) -> list[Source]:
    """
    Lấy danh sách Source của Case, sắp xếp theo created_at ASC, id ASC.
    Case không tồn tại -> NotFoundError.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    stmt = select(Source).where(Source.case_id == case_id).order_by(Source.created_at.asc(), Source.id.asc())
    return list(db.execute(stmt).scalars().all())


__all__ = ["add_source", "list_sources"]