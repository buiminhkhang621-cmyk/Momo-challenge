"""Approval service for FlowOps AI.

Apply user-reviewed data to create Case/Task/Source/Event. AI proposals that
have not been reviewed are not written to the database.

Ownership: Backend Team (Case/Task/Source creation, event logging, validation guards).
Transaction invariant: caller owns commit/rollback; service only db.add() and
db.flush(); no unapproved AI writes; workflow service owns state transitions.
"""


from datetime import date
from sqlalchemy.orm import Session
from backend.models.case import Case
from backend.services.case_service import create_case
from backend.services.task_service import create_task
from backend.services.source_service import add_source
from backend.services.event_service import log_event
from backend.services.errors import NotFoundError, ServiceValidationError



def _validate_case_input(reviewed_case: dict) -> None:
    """Validate trường được phép tạo Case (theo D2)."""
    allowed = {"title", "description", "category", "priority"}
    for key in reviewed_case.keys():
        if key not in allowed:
            raise ServiceValidationError(f"Trường '{key}' không được phép tạo Case")

    title = (reviewed_case.get("title") or "").strip()
    description = (reviewed_case.get("description") or "").strip()
    if not title:
        raise ServiceValidationError("title là bắt buộc và không được để trống")
    if not description:
        raise ServiceValidationError("description là bắt buộc và không được để trống")
    if len(title) > 250:
        raise ServiceValidationError("title không được quá 250 ký tự")

    category = str(reviewed_case.get("category", "GENERAL")).strip()
    if len(category) > 80:
        raise ServiceValidationError("category không được quá 80 ký tự")

    priority = str(reviewed_case.get("priority", "MEDIUM")).strip().upper()
    allowed_priority = {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
    if priority not in allowed_priority:
        raise ServiceValidationError(
            f"priority không hợp lệ: {priority}. Phải là một trong {sorted(allowed_priority)}"
        )

def _validate_task_input(reviewed_task: dict) -> None:
    """Validate trường được phép tạo Task (theo D2)."""
    allowed = {"title", "description", "assignee", "due_date", "source_excerpt"}
    for key in reviewed_task.keys():
        if key not in allowed:
            raise ServiceValidationError(f"Trường '{key}' không được phép tạo Task")

    title = (reviewed_task.get("title") or "").strip()
    if not title:
        raise ServiceValidationError("title là bắt buộc và không được để trống")
    if len(title) > 250:
        raise ServiceValidationError("title không được quá 250 ký tự")

    description = reviewed_task.get("description")
    if description is not None:
        description = str(description).strip()
        if len(description) == 0:
            description = None

    assignee = reviewed_task.get("assignee")
    if assignee is not None:
        assignee = str(assignee).strip()
        if len(assignee) == 0:
            assignee = None
        elif len(assignee) > 120:
            raise ServiceValidationError("assignee không được quá 120 ký tự")

    due_date = reviewed_task.get("due_date")
    if due_date is not None and not isinstance(due_date, date):
        raise ServiceValidationError("due_date phải là datetime.date hoặc None")


def apply_approved_case(
    db: Session,
    *,
    reviewed_case: dict,
    reviewed_tasks: list[dict],
    source_type: str,
    source_content: str,
    actor: str,
) -> dict:
    """
    Áp dụng dữ liệu Case đã được người dùng duyệt.

    1. Validate reviewed_case (D2 fields).
    2. Validate từng reviewed_task (D2 fields).
    3. Validate source_type/source_content (D3) và actor.
    4. Tạo Case → Source → Tasks → ghi Event cùng transaction.
    5. Chỉ flush(), caller commit/rollback.

    Trả về dict: {"case": Case, "tasks": [Task,...], "source": Source, "events": [Event,...]}
    """
    actor = (actor or "").strip()
    if not actor:
        raise ServiceValidationError("actor là bắt buộc và không được để trống")

    _validate_case_input(reviewed_case)
    source_type = str(source_type or "").strip().upper()
    allowed_source_types = {"COMPLAINT", "CHAT", "MEETING", "FIELD_NOTE", "OTHER"}
    if source_type not in allowed_source_types:
        raise ServiceValidationError(
            f"source_type không hợp lệ: {source_type}"
        )
    source_content = (source_content or "").strip()
    if not source_content:
        raise ServiceValidationError("source_content là bắt buộc và không được để trống")

    # 1. Tạo Case
    case = create_case(
        db,
        title=reviewed_case["title"],
        description=reviewed_case["description"],
        category=reviewed_case.get("category", "GENERAL"),
        priority=reviewed_case.get("priority", "MEDIUM"),
    )

    # 2. Tạo Source
    source = add_source(
        db,
        case_id=case.id,
        source_type=source_type,
        content=source_content,
    )

    # 3. Tạo Tasks
    tasks = []
    for task_input in reviewed_tasks:
        _validate_task_input(task_input)
        task = create_task(
            db,
            case_id=case.id,
            title=task_input["title"],
            description=task_input.get("description"),
            assignee=task_input.get("assignee"),
            due_date=task_input.get("due_date"),
        )
        tasks.append(task)

    # 4. Ghi Event
    case_created_event = log_event(
        db,
        case_id=case.id,
        actor=actor,
        action="CASE_CREATED",
        details={"source_id": source.id},
    )

    source_attached_event = log_event(
        db,
        case_id=case.id,
        actor=actor,
        action="SOURCE_ATTACHED",
        details={"source_id": source.id, "type": source_type},
    )

    # Helper function to check exact excerpt inclusion with normalized whitespace
    def _verify_excerpt(src_text: str, excerpt: str | None) -> tuple[bool, str | None]:
        if not excerpt or not excerpt.strip():
            return False, None
        clean_excerpt = " ".join(excerpt.strip().split())
        clean_src = " ".join(src_text.strip().split())
        if clean_excerpt and clean_excerpt in clean_src:
            return True, excerpt.strip()
        return False, excerpt.strip()

    task_created_events = []
    for idx, task in enumerate(tasks):
        t_input = reviewed_tasks[idx] if idx < len(reviewed_tasks) else {}
        excerpt_raw = t_input.get("source_excerpt")
        verified, clean_excerpt = _verify_excerpt(source_content, excerpt_raw)
        
        evt_details = {
            "task_id": task.id,
            "source_id": source.id,
        }
        if clean_excerpt is not None:
            evt_details["source_excerpt"] = clean_excerpt
            evt_details["excerpt_verified"] = verified
        else:
            evt_details["excerpt_verified"] = False

        evt = log_event(
            db,
            case_id=case.id,
            actor=actor,
            action="TASK_CREATED",
            details=evt_details,
        )
        task_created_events.append(evt)

    events = [case_created_event, source_attached_event] + task_created_events
    db.flush()

    return {
        "case": case,
        "tasks": tasks,
        "source": source,
        "events": events,
    }
__all__ = [
    "apply_approved_case",
    "apply_approved_tasks",
]


def apply_approved_tasks(
    db: Session,
    *,
    case_id: str,
    reviewed_tasks: list[dict],
    source_type: str,
    source_content: str,
    actor: str,
) -> dict:
    """
    Áp dụng dữ liệu Tasks đã được người dùng duyệt vào Case hiện hữu.

    1. Case phải tồn tại và chưa RESOLVED/CLOSED.
    2. Validate từng task input (D2 fields).
    3. Validate source_type/source_content (D3).
    4. Tạo Source + Tasks + ghi Event cùng transaction.
    5. Chỉ flush(), caller commit/rollback.

    Trả về dict: {"case": Case, "tasks": [Task,...], "source": Source, "events": [Event,...]}
    """
    actor = (actor or "").strip()
    if not actor:
        raise ServiceValidationError("actor là bắt buộc và không được để trống")

    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")
    if case.status in ("RESOLVED", "CLOSED"):
        raise ServiceValidationError(
            f"Không thêm Task khi Case đã ở trạng thái {case.status}"
        )

    source_type = str(source_type or "").strip().upper()
    allowed_source_types = {"COMPLAINT", "CHAT", "MEETING", "FIELD_NOTE", "OTHER"}
    if source_type not in allowed_source_types:
        raise ServiceValidationError(
            f"source_type không hợp lệ: {source_type}"
        )
    source_content = (source_content or "").strip()
    if not source_content:
        raise ServiceValidationError("source_content là bắt buộc và không được để trống")

    # Tạo Source
    source = add_source(
        db,
        case_id=case.id,
        source_type=source_type,
        content=source_content,
    )

    # Tạo Tasks
    tasks = []
    for task_input in reviewed_tasks:
        _validate_task_input(task_input)
        task = create_task(
            db,
            case_id=case.id,
            title=task_input["title"],
            description=task_input.get("description"),
            assignee=task_input.get("assignee"),
            due_date=task_input.get("due_date"),
        )
        tasks.append(task)

    # Ghi Event
    source_attached_event = log_event(
        db,
        case_id=case.id,
        actor=actor,
        action="SOURCE_ATTACHED",
        details={"source_id": source.id, "type": source_type},
    )

    def _verify_excerpt_existing(src_text: str, excerpt: str | None) -> tuple[bool, str | None]:
        if not excerpt or not excerpt.strip():
            return False, None
        clean_excerpt = " ".join(excerpt.strip().split())
        clean_src = " ".join(src_text.strip().split())
        if clean_excerpt and clean_excerpt in clean_src:
            return True, excerpt.strip()
        return False, excerpt.strip()

    task_created_events = []
    for idx, task in enumerate(tasks):
        t_input = reviewed_tasks[idx] if idx < len(reviewed_tasks) else {}
        excerpt_raw = t_input.get("source_excerpt")
        verified, clean_excerpt = _verify_excerpt_existing(source_content, excerpt_raw)

        evt_details = {
            "task_id": task.id,
            "source_id": source.id,
        }
        if clean_excerpt is not None:
            evt_details["source_excerpt"] = clean_excerpt
            evt_details["excerpt_verified"] = verified
        else:
            evt_details["excerpt_verified"] = False

        evt = log_event(
            db,
            case_id=case.id,
            actor=actor,
            action="TASK_CREATED",
            details=evt_details,
        )
        task_created_events.append(evt)

    events = [source_attached_event] + task_created_events
    db.flush()

    return {
        "case": case,
        "tasks": tasks,
        "source": source,
        "events": events,
    }