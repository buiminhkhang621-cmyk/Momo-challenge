
"""Aggregated dashboard statistics from SQLite."""

from collections import Counter
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.db.database import get_db
from backend.models.case import Case
from backend.models.task import Task

router = APIRouter(
    prefix="/api/analytics",
    tags=["Analytics"],
)


@router.get("/overview")
def analytics_overview(db: Session = Depends(get_db)):
    case_states = dict(
        db.execute(
            select(Case.status, func.count())
            .group_by(Case.status)
        ).all()
    )

    priorities = dict(
        db.execute(
            select(Case.priority, func.count())
            .group_by(Case.priority)
        ).all()
    )

    task_states = dict(
        db.execute(
            select(Task.status, func.count())
            .group_by(Task.status)
        ).all()
    )

    # Six weeks, including the current partial UTC week.
    today = datetime.now(timezone.utc).date()
    current_monday = today - timedelta(days=today.weekday())
    first_monday = current_monday - timedelta(weeks=5)

    daily_counts = db.execute(
        select(func.date(Case.created_at), func.count())
        .where(
            Case.created_at >= datetime.combine(
                first_monday, time.min
            )
        )
        .group_by(func.date(Case.created_at))
    ).all()

    week_counts = Counter()

    for day_str, count in daily_counts:
        if not day_str:
            continue

        day = date.fromisoformat(str(day_str))
        monday = day - timedelta(days=day.weekday())
        week_counts[monday.isoformat()] += count

    trend = []

    for i in range(6):
        monday = first_monday + timedelta(weeks=i)
        trend.append({
            "week_start": monday.isoformat(),
            "label": monday.strftime("%d %b"),
            "count": week_counts[monday.isoformat()],
        })

    return {
        "success": True,
        "data": {
            "cases": {
                "total": sum(case_states.values()),
                "by_status": {
                    s: case_states.get(s, 0)
                    for s in (
                        "OPEN",
                        "IN_PROGRESS",
                        "PENDING_VERIFICATION",
                        "RESOLVED",
                        "CLOSED",
                    )
                },
                "by_priority": {
                    p: priorities.get(p, 0)
                    for p in (
                        "CRITICAL",
                        "HIGH",
                        "MEDIUM",
                        "LOW",
                    )
                },
            },
            "tasks": {
                "total": sum(task_states.values()),
                "by_status": {
                    s: task_states.get(s, 0)
                    for s in (
                        "TODO",
                        "IN_PROGRESS",
                        "DONE",
                    )
                },
            },
            "incident_trend": trend,
        },
        "warnings": [],
    }
