"""
Evidence model for FlowOps AI.

Represents evidence for case resolution.
"""

from datetime import datetime
from typing import Optional
from sqlalchemy import String, Text, DateTime, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from backend.models.case import Base, utc_now


class Evidence(Base):
    """
    Evidence for case resolution.
    
    Stores metadata about evidence files and notes.
    """
    __tablename__ = "evidence"
    
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(40), ForeignKey("cases.id"), nullable=False, index=True)
    task_id: Mapped[Optional[str]] = mapped_column(String(40), ForeignKey("tasks.id"), nullable=True, index=True)
    file_path: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    uploaded_by: Mapped[str] = mapped_column(String(120), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    
    __table_args__ = (
        CheckConstraint(
            "(file_path IS NOT NULL AND file_path != '') OR (note IS NOT NULL AND note != '')",
            name="check_evidence_not_empty"
        ),
    )
    
    def __repr__(self) -> str:
        return f"<Evidence(id='{self.id}', case_id='{self.case_id}', task_id='{self.task_id}')>"