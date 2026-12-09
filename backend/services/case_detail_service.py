"""
Case detail service for FlowOps AI.

Truy vấn tổng hợp dữ liệu của một Case: Case, Tasks, Sources, Events,
Evidence, Resolution. Chỉ đọc, không ghi DB.
"""

from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy import select
from backend.models.case import Case
from backend.models.task import Task
from backend.models.source import Source
from backend.models.event import Event
from backend.models.evidence import Evidence
from backend.models.resolution import Resolution
from backend.services.errors import NotFoundError


def get_case_detail(db: Session, *, case_id: str) -> dict:
    """
    Lấy dữ liệu chi tiết của Case.

    Trả về dict chứa các ORM objects:
    {
        "case": Case,
        "tasks": [Task, ...],
        "sources": [Source, ...],
        "events": [Event, ...],
        "evidence": [Evidence, ...],
        "resolution": Resolution | None,
    }

    Case không tồn tại -> NotFoundError.
    """
    case = db.get(Case, case_id)
    if case is None:
        raise NotFoundError(f"Không tìm thấy Case với id={case_id}")

    tasks = list(
        db.execute(
            select(Task).where(Task.case_id == case_id).order_by(Task.created_at.asc(), Task.id.asc())
        ).scalars().all()
    )

    sources = list(
        db.execute(
            select(Source).where(Source.case_id == case_id).order_by(Source.created_at.asc(), Source.id.asc())
        ).scalars().all()
    )

    events = list(
        db.execute(
            select(Event).where(Event.case_id == case_id).order_by(Event.timestamp.asc(), Event.id.asc())
        ).scalars().all()
    )

    evidence = list(
        db.execute(
            select(Evidence).where(Evidence.case_id == case_id).order_by(Evidence.uploaded_at.asc(), Evidence.id.asc())
        ).scalars().all()
    )

    resolution = list(
        db.execute(
            select(Resolution).where(Resolution.case_id == case_id)
        ).scalars().all()
    )
    resolution = resolution[0] if resolution else None

    return {
        "case": case,
        "tasks": tasks,
        "sources": sources,
        "events": events,
        "evidence": evidence,
        "resolution": resolution,
    }


__all__ = ["get_case_detail"]