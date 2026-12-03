"""Resolution service for FlowOps AI.

Manage verified Resolution records (case resolution results confirmed by a user).

Ownership: Backend Team (Resolution management, verified resolution creation, case resolution).
Transaction invariant: receives SQLAlchemy Session from caller; only db.add() and
db.flush(), no self commit(); create Resolution first, then call D4
change_case_status to move Case to RESOLVED in the same Session/transaction; does
not set Case.status directly; does not create a duplicate CASE_RESOLVED event
(D4 owns that event).
"""


from datetime import datetime, timezone
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select, func
from backend.models.resolution import Resolution
from backend.models.case import Case
from backend.models.task import Task
from backend.models.evidence import Evidence
from backend.services.workflow_service import change_case_status
from backend.services.errors import NotFoundError, ServiceValidationError, ConflictError
import uuid

MAX_SUMMARY_LEN = 10_000

def create_verified_resolution(
    db: Session,
    *,
    case_id: str,
    summary: str,
    actor: str,
    customer_reply_draft: Optional[str] = None,
) -> Resolution:
    """
    Tạo Resolution đã được người dùng xác nhận cho Case.

    - Case tồn tại, status phải PENDING_VERIFICATION.
    - Có >=1 Task và tất cả Task DONE.
    - Có >=1 Evidence thuộc Case.
    - Chưa có Resolution cho Case (UNIQUE case_id là lớp bảo vệ cuối).
    - summary/actor không rỗng; customer_reply_draft optional.
    - verified_by = actor, verified_at = giờ server UTC.
    - Chỉ db.add() + db.flush(), không commit.
    - Không set Case.status (để D4 quản lý).
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    if case.status != "PENDING_VERIFICATION":
        raise ConflictError(
            f"Không tạo Resolution khi Case ở trạng thái {case.status}. "
            "Bắt buộc: PENDING_VERIFICATION"
        )

    summary = (summary or "").strip()
    if not summary:
        raise ServiceValidationError("summary là bắt buộc và không được để trống")
    if len(summary) > MAX_SUMMARY_LEN:
        raise ServiceValidationError(f"summary không được quá {MAX_SUMMARY_LEN} ký tự")

    actor = (actor or "").strip()
    if not actor:
        raise ServiceValidationError("actor là bắt buộc và không được để trống")
    if len(actor) > 120:
        raise ServiceValidationError("actor không được quá 120 ký tự")

    if customer_reply_draft is not None:
        customer_reply_draft = str(customer_reply_draft).strip()
        if len(customer_reply_draft) == 0:
            customer_reply_draft = None
        elif len(customer_reply_draft) > MAX_REPLY_DRAFT_LEN:
            raise ServiceValidationError(
                f"customer_reply_draft không được quá {MAX_REPLY_DRAFT_LEN} ký tự"
            )

    # Có >=1 Task và tất cả DONE
    tasks = db.execute(
        select(Task).where(Task.case_id == case_id)
    ).scalars().all()
    if len(tasks) == 0:
        raise ConflictError("Không tạo Resolution khi Case chưa có Task nào")
    if any(t.status != "DONE" for t in tasks):
        raise ConflictError("Không tạo Resolution khi còn Task chưa DONE")

    # Có >=1 Evidence thuộc Case
    evidence_count = db.execute(
        select(func.count(Evidence.id)).where(Evidence.case_id == case_id)
    ).scalar_one()
    if evidence_count == 0:
        raise ConflictError("Không tạo Resolution khi Case chưa có Evidence")

    # Chưa có Resolution (UNIQUE case_id cũng ngăn chặn ở DB)
    existing = db.execute(
        select(Resolution).where(Resolution.case_id == case_id)
    ).scalars().first()
    if existing is not None:
        raise ConflictError(f"Case {case_id} đã có Resolution")

    resolution = Resolution(
        id=_generate_resolution_id(),
        case_id=case_id,
        summary=summary,
        verified_by=actor,
        verified_at=utc_now(),
        customer_reply_draft=customer_reply_draft,
    )
    db.add(resolution)
    db.flush()
    return resolution


def get_case_resolution(db: Session, *, case_id: str) -> Optional[Resolution]:
    """
    Lấy Resolution của Case.

    - Case không tồn tại -> NotFoundError.
    - Case tồn tại nhưng chưa có Resolution -> None.
    - Read-only.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    return db.execute(
        select(Resolution).where(Resolution.case_id == case_id)
    ).scalars().first()
MAX_REPLY_DRAFT_LEN = 10_000


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _generate_resolution_id() -> str:
    return f"RES-{uuid.uuid4().hex}"


def _is_blank(value: Optional[str]) -> bool:
    return value is None or str(value).strip() == ""

def verify_and_resolve_case(
    db: Session,
    *,
    case_id: str,
    summary: str,
    actor: str,
    customer_reply_draft: Optional[str] = None,
) -> dict:
    """
    Verify resolution và chuyển Case sang RESOLVED trong một Session/transaction.

    1. Tạo Resolution qua create_verified_resolution (validate Case/Task/Evidence/content).
    2. Gọi D4 change_case_status(target_status="RESOLVED") -> chuyển status
       và ghi chính xác 1 event CASE_RESOLVED.
    3. Chỉ flush(), không commit(); caller quản lý transaction.
    4. Trả về {"case": Case, "resolution": Resolution}.

    Nếu workflow chuyển trạng thái thất bại, caller rollback toàn bộ
    (bao gồm Resolution vừa tạo) -> không để Resolution trôi dậy.
    """
    resolution = create_verified_resolution(
        db,
        case_id=case_id,
        summary=summary,
        actor=actor,
        customer_reply_draft=customer_reply_draft,
    )

    case = change_case_status(
        db,
        case_id=case_id,
        target_status="RESOLVED",
        actor=actor,
    )
    db.flush()

    return {"case": case, "resolution": resolution}


__all__ = [
    "create_verified_resolution",
    "get_case_resolution",
    "verify_and_resolve_case",
]