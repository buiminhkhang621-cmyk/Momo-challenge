"""
Case model for FlowOps AI.

Represents a customer complaint case.
"""

from datetime import datetime, timezone
from sqlalchemy import String, Text, DateTime, CheckConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    """Return current UTC datetime with timezone."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base class for all ORM models."""
    pass


class Case(Base):
    """
    Customer complaint case.
    
    Represents a customer complaint that needs to be tracked and resolved.
    """
    __tablename__ = "cases"
    
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False, default="GENERAL")
    priority: Mapped[str] = mapped_column(String(10), nullable=False, default="MEDIUM")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="OPEN", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)
    
    __table_args__ = (
        CheckConstraint("status IN ('OPEN','IN_PROGRESS','PENDING_VERIFICATION','RESOLVED','CLOSED')", name="check_case_status"),
        CheckConstraint("priority IN ('LOW','MEDIUM','HIGH','CRITICAL')", name="check_case_priority"),
    )
    
    def __repr__(self) -> str:
        return f"<Case(id='{self.id}', title='{self.title}', status='{self.status}')>"