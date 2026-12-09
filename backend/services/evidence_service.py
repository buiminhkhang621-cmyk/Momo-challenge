"""Evidence service for FlowOps AI.

Store and retrieve Evidence metadata (images or field notes) attached to Case/Task.

Ownership: Backend Team (Evidence storage, retrieval, event logging).
Transaction invariant: receives SQLAlchemy Session from caller; only db.add() and
db.flush(), no self commit(); writes Event EVIDENCE_ADDED in the same transaction
as Evidence creation; caller owns commit/rollback.
"""


from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select
from backend.models.evidence import Evidence
from backend.models.case import Case
from backend.models.task import Task
from backend.models.event import Event
from backend.services.event_service import log_event
from backend.services.errors import NotFoundError, ServiceValidationError
import uuid

ALLOWED_EVIDENCE_CASE_STATUSES = {"IN_PROGRESS", "PENDING_VERIFICATION"}


def _generate_evidence_id() -> str:
    return f"EVD-{uuid.uuid4().hex}"


def _is_blank(value: Optional[str]) -> bool:
    return value is None or str(value).strip() == ""


def _validate_file_path(file_path: Optional[str]) -> Optional[str]:
    if _is_blank(file_path):
        return None
    file_path = str(file_path).strip()
    if file_path.startswith("/") or file_path.startswith("\\"):
        raise ServiceValidationError("file_path không được là đường dẫn tuyệt đối")
    if ".." in file_path:
        raise ServiceValidationError("file_path không được chứa '..'")
    if len(file_path) > 500:
        raise ServiceValidationError("file_path không được quá 500 ký tự")
    return file_path

def create_evidence(
    db: Session,
    *,
    case_id: str,
    uploaded_by: str,
    task_id: Optional[str] = None,
    file_path: Optional[str] = None,
    note: Optional[str] = None,
) -> Evidence:
    """
    Tạo Evidence mới gắn vào Case (và Task nếu có).

    - Kiểm tra Case tồn tại (NotFoundError).
    - Case phải ở IN_PROGRESS hoặc PENDING_VERIFICATION (theo quy ước D5).
    - Nếu có task_id: Task tồn tại và Task.case_id == case_id.
    - file_path hoặc note phải có ít nhất một giá trị thật.
    - uploaded_by không được rỗng.
    - Sinh ID EVD-<uuid hex>; chỉ db.add() + db.flush(), không commit.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    if case.status not in ALLOWED_EVIDENCE_CASE_STATUSES:
        raise ServiceValidationError(
            f"Không thêm Evidence khi Case ở trạng thái {case.status}. "
            f"Cho phép: {sorted(ALLOWED_EVIDENCE_CASE_STATUSES)}"
        )

    if task_id is not None:
        task = db.get(Task, task_id)
        if task is None:
            raise NotFoundError(f"Không tìm thấy Task với id={task_id}")
        if task.case_id != case_id:
            raise ServiceValidationError(
                f"Task {task_id} không thuộc Case {case_id}"
            )

    uploaded_by = (uploaded_by or "").strip()
    if not uploaded_by:
        raise ServiceValidationError("uploaded_by là bắt buộc và không được để trống")
    if len(uploaded_by) > 120:
        raise ServiceValidationError("uploaded_by không được quá 120 ký tự")

    file_path = _validate_file_path(file_path)
    if note is not None:
        note = note.strip()
        if len(note) == 0:
            note = None

    if file_path is None and note is None:
        raise ServiceValidationError(
            "Phải có ít nhất một trong file_path hoặc note không rỗng"
        )

    evidence = Evidence(
        id=_generate_evidence_id(),
        case_id=case_id,
        task_id=task_id,
        file_path=file_path,
        note=note,
        uploaded_by=uploaded_by,
    )
    db.add(evidence)
    db.flush()
    return evidence


def get_evidence(db: Session, evidence_id: str) -> Optional[Evidence]:
    """Lấy Evidence theo ID. Không tìm thấy -> None."""
    return db.get(Evidence, evidence_id)


def list_case_evidence(
    db: Session,
    *,
    case_id: str,
    task_id: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
) -> list[Evidence]:
    """
    Lấy danh sách Evidence của Case, sắp xếp theo uploaded_at ASC, id ASC.

    - Kiểm tra Case tồn tại (NotFoundError).
    - Nếu có task_id, xác minh Task thuộc Case trước khi filter.
    - Pagination: 1 <= limit <= 100, offset >= 0.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    if task_id is not None:
        task = db.get(Task, task_id)
        if task is None:
            raise NotFoundError(f"Không tìm thấy Task với id={task_id}")
        if task.case_id != case_id:
            raise ServiceValidationError(
                f"Task {task_id} không thuộc Case {case_id}"
            )

    if limit < 1:
        limit = 1
    if limit > 100:
        limit = 100
    if offset < 0:
        offset = 0

    stmt = select(Evidence).where(Evidence.case_id == case_id)
    if task_id is not None:
        stmt = stmt.where(Evidence.task_id == task_id)

    stmt = stmt.order_by(Evidence.uploaded_at.asc(), Evidence.id.asc())
    stmt = stmt.offset(offset).limit(limit)
    return list(db.execute(stmt).scalars().all())


def record_field_update(
    db: Session,
    *,
    case_id: str,
    uploaded_by: str,
    task_id: Optional[str] = None,
    file_path: Optional[str] = None,
    note: Optional[str] = None,
) -> dict:
    """
    Ghi một bản ghi Evidence cùng với Event EVIDENCE_ADDED trong cùng transaction.

    - Tạo Evidence qua create_evidence (validate Case/Task/content).
    - Ghi Event EVIDENCE_ADDED cùng Session.
    - Chỉ flush(), không commit(); caller quản lý transaction.
    - Trả về {"evidence": Evidence, "event": Event}.
    """
    evidence = create_evidence(
        db,
        case_id=case_id,
        uploaded_by=uploaded_by,
        task_id=task_id,
        file_path=file_path,
        note=note,
    )

    event = log_event(
        db,
        case_id=case_id,
        actor=uploaded_by,
        action="EVIDENCE_ADDED",
        details={
            "evidence_id": evidence.id,
            "task_id": task_id,
            "has_file": file_path is not None,
            "has_note": note is not None,
        },
    )
    db.flush()

    return {"evidence": evidence, "event": event}


__all__ = [
    "create_evidence",
    "get_evidence",
    "list_case_evidence",
    "record_field_update",
]