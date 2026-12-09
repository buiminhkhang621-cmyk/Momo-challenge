"""
Operational Readiness Service for FlowOps AI (Phase A).

Deterministic validation for Cases and Tasks:
- Pre-approval: evaluate_proposal_readiness (read-only, no DB)
- Post-approval: evaluate_case_readiness (read-only from DB)
"""

import re
from datetime import date
from typing import Any, Optional
from sqlalchemy.orm import Session

from backend.models.case import Case
from backend.models.task import Task
from backend.services.errors import NotFoundError


POLICIES = {
    "GENERAL": {"required": ["title"], "recommended": ["assignee", "due_date"]},
    "EQUIPMENT_ISSUE": {"required": ["title"], "recommended": ["assignee", "due_date", "machine_id"]},
    "QUALITY_ISSUE": {"required": ["title"], "recommended": ["assignee", "due_date", "batch_id"]},
    "PACKAGING_DEFECT": {"required": ["title"], "recommended": ["assignee", "due_date", "machine_id"]},
}

AMBIGUOUS_DEADLINE_PATTERNS = [
    r"\bsớm\b",
    r"\btrước khi\b",
    r"\bcuối tuần\b",
    r"\bđầu tuần\b",
    r"\bngay\b",
    r"\bkịp thời\b",
    r"\blô tiếp theo\b",
    r"\bkhi xong\b",
]

VAGUE_ACTION_PATTERNS = [
    r"^xử lý( giúp)?$",
    r"^kiểm tra$",
    r"^làm đi$",
    r"^hỗ trợ$",
    r"^follow up$",
    r"^xem lại$",
]


def _match_policy(category: Optional[str]) -> dict:
    cat = (category or "GENERAL").strip().upper()
    if cat in POLICIES:
        return POLICIES[cat]
    if "EQUIP" in cat or "MÁY" in cat or "MACHINE" in cat or "PACKAGING" in cat:
        return POLICIES["EQUIPMENT_ISSUE"]
    if "QUALITY" in cat or "CHẤT LƯỢNG" in cat or "BATCH" in cat or "LÔ" in cat:
        return POLICIES["QUALITY_ISSUE"]
    return POLICIES["GENERAL"]


def _has_ambiguous_due_date_mention(text: Optional[str]) -> bool:
    if not text:
        return False
    lower = text.lower()
    return any(re.search(pat, lower) for pat in AMBIGUOUS_DEADLINE_PATTERNS)


def _has_vague_action(title: str, description: Optional[str] = None) -> bool:
    clean_title = (title or "").strip().lower()
    clean_desc = (description or "").strip().lower()
    for pat in VAGUE_ACTION_PATTERNS:
        if re.search(pat, clean_title):
            if not clean_desc or len(clean_desc) < 10:
                return True
    return False


def _check_context_fields(
    policy: dict,
    text_corpus: str,
) -> list[dict[str, str]]:
    flags = []
    recommended = policy.get("recommended", [])
    if "machine_id" in recommended:
        # Check if a specific machine identifier (e.g. máy A, máy M-01, máy 2, machine 3) is present
        # Words like 'dán', 'hút', 'in' without an identifier mean the specific machine ID is still missing
        has_machine = bool(re.search(r"\b(?:máy|machine)\s+(?:số\s*)?[a-zA-Z0-9_-]+(?:\s+[a-zA-Z0-9_-]+)?", text_corpus, re.IGNORECASE))
        # Exclude generic noun combinations like "máy dán nhãn", "máy đóng gói" unless followed by a specific ID
        specific_machine = bool(re.search(r"\b(?:máy|machine)(?:\s+[\w\s]{1,15})?\s+([A-Z0-9]|[0-9]+|[A-Z]-\d+)\b", text_corpus, re.IGNORECASE))
        if not specific_machine:
            flags.append({
                "code": "MISSING_MACHINE_ID",
                "field": "machine_id",
                "severity": "WARNING",
                "message": "Chưa rõ mã máy cần kiểm tra trong nội dung sự cố",
            })
    if "batch_id" in recommended:
        has_batch = bool(re.search(r"\b(lô|batch)\s+[a-zA-Z0-9_-]+", text_corpus, re.IGNORECASE))
        if not has_batch:
            flags.append({
                "code": "MISSING_BATCH_ID",
                "field": "batch_id",
                "severity": "WARNING",
                "message": "Chưa rõ mã lô sản phẩm liên quan trong nội dung sự cố",
            })
    return flags


def evaluate_proposal_readiness(
    *,
    proposed_case: Optional[dict] = None,
    proposed_tasks: list[dict],
    raw_text: Optional[str] = None,
) -> dict[str, Any]:
    """
    Validate a proposal before approval. MUST NOT touch DB.
    """
    category = None
    case_desc = ""
    case_title = ""
    if proposed_case:
        category = proposed_case.get("category")
        case_desc = proposed_case.get("description") or ""
        case_title = proposed_case.get("title") or ""

    policy = _match_policy(category)
    combined_corpus = f"{raw_text or ''} {case_title} {case_desc}".strip()

    task_checks = []
    missing_fields_set: set[str] = set()
    overall_status = "READY"

    # Context check at case level
    context_flags = _check_context_fields(policy, combined_corpus)
    for cf in context_flags:
        missing_fields_set.add(cf["field"])

    if not proposed_tasks:
        missing_fields_set.add("tasks")
        overall_status = "NEEDS_CLARIFICATION"

    for idx, t in enumerate(proposed_tasks):
        title = (t.get("title") or "").strip()
        assignee = t.get("assignee")
        due_date = t.get("due_date")
        desc = t.get("description")
        task_flags = []

        if not title:
            task_flags.append({
                "code": "EMPTY_TITLE",
                "field": "title",
                "severity": "CRITICAL",
                "message": "Tiêu đề công việc không được để trống",
            })
            missing_fields_set.add("title")

        if not assignee or not str(assignee).strip():
            task_flags.append({
                "code": "MISSING_ASSIGNEE",
                "field": "assignee",
                "severity": "WARNING",
                "message": "Chưa xác định người phụ trách",
            })
            missing_fields_set.add("assignee")

        if due_date is None:
            task_flags.append({
                "code": "MISSING_DUE_DATE",
                "field": "due_date",
                "severity": "WARNING",
                "message": "Chưa xác định ngày đến hạn",
            })
            missing_fields_set.add("due_date")
            # Ambiguity check
            if _has_ambiguous_due_date_mention(raw_text) or _has_ambiguous_due_date_mention(title):
                task_flags.append({
                    "code": "AMBIGUOUS_DUE_DATE",
                    "field": "due_date",
                    "severity": "WARNING",
                    "message": "Thời hạn được đề cập mơ hồ trong transcript, cần xác nhận ngày cụ thể",
                })

        if _has_vague_action(title, desc):
            task_flags.append({
                "code": "INSUFFICIENT_ACTION_DETAIL",
                "field": "title",
                "severity": "WARNING",
                "message": "Hành động công việc còn chung chung, cần bổ sung chi tiết xử lý",
            })

        # Add context flags to task checks if relevant
        for cf in context_flags:
            task_flags.append(cf)

        # Status for this task
        if any(f["severity"] == "CRITICAL" for f in task_flags):
            t_status = "INCOMPLETE"
        elif task_flags:
            t_status = "NEEDS_CLARIFICATION"
        else:
            t_status = "READY"

        task_checks.append({
            "task_id": None,
            "proposal_index": idx,
            "title": title or None,
            "status": t_status,
            "flags": task_flags,
        })

    # Determine overall status
    if any(tc["status"] == "INCOMPLETE" for tc in task_checks):
        overall_status = "INCOMPLETE"
    elif any(tc["status"] == "NEEDS_CLARIFICATION" for tc in task_checks) or context_flags:
        overall_status = "NEEDS_CLARIFICATION"

    warnings = []
    if missing_fields_set:
        warnings.append("Vui lòng xác nhận các trường thiếu trước khi giao việc")

    return {
        "case_id": None,
        "readiness_status": overall_status,
        "task_checks": task_checks,
        "missing_fields": sorted(list(missing_fields_set)),
        "warnings": warnings,
    }


def evaluate_case_readiness(
    db: Session,
    *,
    case_id: str,
    required_policy: str = "AUTO",
) -> dict[str, Any]:
    """
    Pure read-only validation on already-saved Case/Task/Source.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    policy_name = case.category if required_policy == "AUTO" else required_policy
    policy = _match_policy(policy_name)

    # Read tasks
    tasks = db.query(Task).filter(Task.case_id == case.id).all()
    # Read sources for context
    sources_text = " ".join([s.content for s in getattr(case, "sources", []) if s.content])
    combined_corpus = f"{case.title} {case.description or ''} {sources_text}".strip()

    context_flags = _check_context_fields(policy, combined_corpus)
    missing_fields_set: set[str] = set()
    for cf in context_flags:
        missing_fields_set.add(cf["field"])

    task_checks = []
    for t in tasks:
        # If task is already DONE, skip deadline warnings
        if t.status == "DONE":
            task_checks.append({
                "task_id": t.id,
                "proposal_index": None,
                "title": t.title,
                "status": "NOT_APPLICABLE",
                "flags": [],
            })
            continue

        task_flags = []
        if not t.title or not t.title.strip():
            task_flags.append({
                "code": "EMPTY_TITLE",
                "field": "title",
                "severity": "CRITICAL",
                "message": "Tiêu đề công việc không được để trống",
            })
            missing_fields_set.add("title")

        if not t.assignee or not t.assignee.strip():
            task_flags.append({
                "code": "MISSING_ASSIGNEE",
                "field": "assignee",
                "severity": "WARNING",
                "message": "Chưa xác định người phụ trách",
            })
            missing_fields_set.add("assignee")

        if t.due_date is None:
            task_flags.append({
                "code": "MISSING_DUE_DATE",
                "field": "due_date",
                "severity": "WARNING",
                "message": "Chưa xác định ngày đến hạn",
            })
            missing_fields_set.add("due_date")

        for cf in context_flags:
            task_flags.append(cf)

        if any(f["severity"] == "CRITICAL" for f in task_flags):
            t_status = "INCOMPLETE"
        elif task_flags:
            t_status = "NEEDS_CLARIFICATION"
        else:
            t_status = "READY"

        task_checks.append({
            "task_id": t.id,
            "proposal_index": None,
            "title": t.title,
            "status": t_status,
            "flags": task_flags,
        })

    if any(tc["status"] == "INCOMPLETE" for tc in task_checks):
        overall_status = "INCOMPLETE"
    elif any(tc["status"] == "NEEDS_CLARIFICATION" for tc in task_checks) or context_flags:
        overall_status = "NEEDS_CLARIFICATION"
    else:
        overall_status = "READY"

    warnings = []
    if missing_fields_set:
        warnings.append("Vui lòng xác nhận các trường thiếu trước khi giao việc")

    return {
        "case_id": case.id,
        "readiness_status": overall_status,
        "task_checks": task_checks,
        "missing_fields": sorted(list(missing_fields_set)),
        "warnings": warnings,
    }
