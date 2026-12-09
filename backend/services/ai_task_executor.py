
"""Execute safe AI tasks without modifying the database."""

import re
from typing import Any

from sqlalchemy.orm import Session

from backend.integrations.asr_adapter import LABEL_AI_READ_ONLY
from backend.services.incident_search_service import search_incidents


BLOCKED_KEYWORDS = (
    "gửi email", "send email",
    "xóa", "delete",
    "sửa chữa", "thay thế",
    "tạo case", "tạo task",
    "cập nhật", "update",
    "duyệt", "approve",
    "đóng case", "thanh toán",
)


def execute_safe_task(
    db: Session,
    *,
    task: dict[str, Any],
    transcript: str,
    all_tasks: list[dict[str, Any]],
) -> dict[str, Any]:

    title = str(task.get("title") or "").strip()

    # Only execute AI read-only tasks
    if task.get("routing_label") != LABEL_AI_READ_ONLY:
        return {
            "task_title": title,
            "status": "SKIPPED",
            "reason": "Human review required",
        }

    lowered = title.casefold()

    # Block potentially unsafe operations
    if any(word in lowered for word in BLOCKED_KEYWORDS):
        return {
            "task_title": title,
            "status": "SKIPPED",
            "reason": "Unsafe action",
        }

    # TOOL 1: Search previous incidents
    if re.search(
        r"\b(?:tìm(?:\s+lại|\s+kiếm)?|tra cứu|search)\b",
        lowered,
    ):
        query = re.sub(
            r"^(?:(?:[\wÀ-ỹ]+)\s+)?"
            r"(?:hãy\s+)?"
            r"(?:tìm(?:\s+lại|\s+kiếm)?|tra cứu|search)\s+",
            "",
            title,
            count=1,
            flags=re.I,
        ).strip() or title

        result = search_incidents(
            db,
            query_text=query,
            top_k=3,
        )

        return {
            "task_title": title,
            "tool": "SEARCH_CASES",
            "status": "COMPLETED",
            "output": result,
            "requires_human_approval": False,
        }

    # TOOL 2: Generate meeting recap draft
    if any(
        word in lowered
        for word in ("tóm tắt", "tổng hợp", "recap")
    ):
        action_items = [
            {
                "title": item.get("title"),
                "assignee": item.get("assignee"),
                "due_date": item.get("due_date"),
            }
            for item in all_tasks[:20]
            if item.get("title")
            and item.get("routing_label") != LABEL_AI_READ_ONLY
        ]

        return {
            "task_title": title,
            "tool": "MEETING_RECAP",
            "status": "COMPLETED",
            "output": {
                "draft": True,
                "transcript_excerpt": transcript[:500],
                "action_items": action_items,
            },
            "requires_human_approval": False,
        }

    return {
        "task_title": title,
        "status": "SKIPPED",
        "reason": "No allowlisted tool",
    }
