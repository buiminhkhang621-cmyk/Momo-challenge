"""
Follow-up Service for FlowOps AI (Phase C).

Exception-based pre-deadline attention query.
Read-only query for dashboard attention items:
- OVERDUE (CRITICAL)
- DUE_SOON (HIGH)
- MISSING_ASSIGNEE (MEDIUM)
- MISSING_DUE_DATE (MEDIUM)
"""

from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from sqlalchemy.orm import Session
from sqlalchemy import select, and_

from backend.models.case import Case
from backend.models.task import Task

# UTC+7 timezone offset for Asia/Ho_Chi_Minh
VN_TIMEZONE = timezone(timedelta(hours=7))


def _get_current_vn_date() -> date:
    return datetime.now(VN_TIMEZONE).date()


def get_attention_items(
    db: Session,
    *,
    as_of: Optional[date] = None,
    days_ahead: int = 2,
    limit: int = 20,
) -> dict[str, Any]:
    """
    Read-only query for tasks needing attention.
    Injected as_of for deterministic tests; defaults to VN current date.
    """
    if as_of is None:
        as_of = _get_current_vn_date()

    if days_ahead < 0:
        days_ahead = 0
    elif days_ahead > 14:
        days_ahead = 14

    if limit < 1:
        limit = 1
    elif limit > 100:
        limit = 100

    # Query active tasks joined with active cases (exclude CLOSED / RESOLVED cases and DONE tasks)
    stmt = (
        select(Task, Case)
        .join(Case, Task.case_id == Case.id)
        .where(
            and_(
                Task.status != "DONE",
                Case.status.notin_(["CLOSED", "RESOLVED"]),
            )
        )
    )

    rows = db.execute(stmt).all()

    items = []
    summary_counts = {
        "overdue": 0,
        "due_soon": 0,
        "missing_assignee": 0,
        "missing_due_date": 0,
    }

    SEVERITY_ORDER = {
        "CRITICAL": 4,
        "HIGH": 3,
        "MEDIUM": 2,
        "LOW": 1,
    }

    for task, case in rows:
        flags = []
        days_left = None
        has_overdue = False
        has_due_soon = False
        has_missing_assignee = False
        has_missing_due_date = False

        # 1. Check due_date
        if task.due_date is None:
            flags.append("MISSING_DUE_DATE")
            has_missing_due_date = True
        else:
            delta_days = (task.due_date - as_of).days
            days_left = delta_days
            if delta_days < 0:
                flags.append("OVERDUE")
                has_overdue = True
            elif 0 <= delta_days <= days_ahead:
                flags.append("DUE_SOON")
                has_due_soon = True

        # 2. Check assignee
        if not task.assignee or not task.assignee.strip():
            flags.append("MISSING_ASSIGNEE")
            has_missing_assignee = True

        # Only create attention card if there is at least one flag
        if not flags:
            continue

        # Update summary counts (each flag increments respective count)
        if has_overdue:
            summary_counts["overdue"] += 1
        if has_due_soon:
            summary_counts["due_soon"] += 1
        if has_missing_assignee:
            summary_counts["missing_assignee"] += 1
        if has_missing_due_date:
            summary_counts["missing_due_date"] += 1

        # Determine overall severity for the card
        if has_overdue:
            severity = "CRITICAL"
        elif has_due_soon:
            severity = "HIGH"
        else:
            severity = "MEDIUM"

        items.append({
            "case_id": case.id,
            "task_id": task.id,
            "title": task.title,
            "assignee": task.assignee,
            "due_date": task.due_date.isoformat() if task.due_date else None,
            "days_left": days_left,
            "flags": flags,
            "severity": severity,
            "_sort_severity": SEVERITY_ORDER[severity],
            "_sort_due_date": task.due_date or date.max,
        })

    # Sort items deterministically: severity desc, due_date asc (nulls last), task_id asc
    items.sort(key=lambda x: (-x["_sort_severity"], x["_sort_due_date"], x["task_id"]))

    total_count = len(items)
    # Strip internal sort keys and apply limit
    sliced_items = []
    for it in items[:limit]:
        clean_item = {k: v for k, v in it.items() if not k.startswith("_")}
        sliced_items.append(clean_item)

    return {
        "as_of": as_of.isoformat(),
        "days_ahead": days_ahead,
        "summary": summary_counts,
        "items": sliced_items,
        "total": total_count,
    }
