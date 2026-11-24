"""
Task model for FlowOps AI.

Represents a task associated with a case.
"""

from datetime import datetime, date
from typing import Optional
from sqlalchemy import String, Text, DateTime, Date, CheckConstraint, Index, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from backend.models.case import Base, utc_now


class Task(Base):
    """
    Task associated with a case.
    
    Represents a task that needs to be completed to resolve a case.
    """
    __tablename__ = "tasks"
    
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(40), ForeignKey("cases.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    assignee: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="TODO")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
    
    __table_args__ = (
        CheckConstraint("status IN ('TODO','IN_PROGRESS','DONE')", name="check_task_status"),
        Index("ix_tasks_case_status", "case_id", "status"),
    )
    
    def __repr__(self) -> str:
        return f"<Task(id='{self.id}', case_id='{self.case_id}', title='{self.title}')>"