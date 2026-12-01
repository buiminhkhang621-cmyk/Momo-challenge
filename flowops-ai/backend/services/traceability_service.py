"""
Traceability service for FlowOps AI (Phase B).

Tracks provenance of a Task back to its source transcript / meeting notes.
Uses Event TASK_CREATED details to retrieve source link and verification status.
"""

from typing import Any, Optional
from sqlalchemy.orm import Session

from backend.models.task import Task
from backend.models.event import Event
from backend.models.source import Source
from backend.services.errors import NotFoundError


def get_task_source_refs(
    db: Session,
    *,
    task_id: str,
) -> dict[str, Any]:
    """
    Get the provenance sources for a task.
    Returns:
    {
        "task_id": str,
        "case_id": str,
        "traceability_status": "VERIFIED_EXCERPT" | "CASE_LEVEL_ONLY" | "NO_SOURCE_LINK",
        "sources": [
            {
                "source_id": str,
                "source_type": str,
                "excerpt": str | None,
                "verified": bool,
                "source_created_at": str | None
            }
        ]
    }
    """
    task = db.get(Task, task_id)
    if task is None:
        raise NotFoundError(f"Không tìm thấy Task với id={task_id}")

    case_id = task.case_id

    # Find the TASK_CREATED event for this task
    # Note: details is JSON; in SQLite / SQLAlchemy, we can filter by case_id and action
    events = (
        db.query(Event)
        .filter(Event.case_id == case_id, Event.action == "TASK_CREATED")
        .order_by(Event.timestamp.desc())
        .all()
    )

    matching_event = None
    for evt in events:
        details = evt.details or {}
        if details.get("task_id") == task_id:
            matching_event = evt
            break

    if matching_event is None:
        # Check if the case has any sources attached
        sources = db.query(Source).filter(Source.case_id == case_id).all()
        if not sources:
            return {
                "task_id": task_id,
                "case_id": case_id,
                "traceability_status": "NO_SOURCE_LINK",
                "sources": [],
            }
        # Case level only
        source_refs = [
            {
                "source_id": s.id,
                "source_type": s.source_type,
                "excerpt": None,
                "verified": False,
                "source_created_at": s.created_at.isoformat() if s.created_at else None,
            }
            for s in sources
        ]
        return {
            "task_id": task_id,
            "case_id": case_id,
            "traceability_status": "CASE_LEVEL_ONLY",
            "sources": source_refs,
        }

    evt_details = matching_event.details or {}
    source_id = evt_details.get("source_id")
    excerpt = evt_details.get("source_excerpt")
    verified = bool(evt_details.get("excerpt_verified", False))

    if not source_id:
        # Event exists but has no source_id
        sources = db.query(Source).filter(Source.case_id == case_id).all()
        if not sources:
            return {
                "task_id": task_id,
                "case_id": case_id,
                "traceability_status": "NO_SOURCE_LINK",
                "sources": [],
            }
        return {
            "task_id": task_id,
            "case_id": case_id,
            "traceability_status": "CASE_LEVEL_ONLY",
            "sources": [
                {
                    "source_id": s.id,
                    "source_type": s.source_type,
                    "excerpt": None,
                    "verified": False,
                    "source_created_at": s.created_at.isoformat() if s.created_at else None,
                }
                for s in sources
            ],
        }

    source = db.get(Source, source_id)
    if source is None:
        return {
            "task_id": task_id,
            "case_id": case_id,
            "traceability_status": "NO_SOURCE_LINK",
            "sources": [],
        }

    # Double-check cross-case safety: Source must belong to the same case_id
    if source.case_id != case_id:
        return {
            "task_id": task_id,
            "case_id": case_id,
            "traceability_status": "NO_SOURCE_LINK",
            "sources": [],
        }

    # Never trust stale Event flags without comparing against the persisted Source.
    # An excerpt may have been edited, removed, or invalidated after approval.
    normalized_excerpt = " ".join(str(excerpt or "").split())
    normalized_source = " ".join(str(source.content or "").split())
    verified = bool(
        verified and normalized_excerpt and normalized_excerpt in normalized_source
    )
    trace_status = "VERIFIED_EXCERPT" if verified else "CASE_LEVEL_ONLY"
    return {
        "task_id": task_id,
        "case_id": case_id,
        "traceability_status": trace_status,
        "sources": [
            {
                "source_id": source.id,
                "source_type": source.source_type,
                "excerpt": excerpt if verified else None,
                "verified": verified,
                "source_created_at": source.created_at.isoformat() if source.created_at else None,
            }
        ],
    }
