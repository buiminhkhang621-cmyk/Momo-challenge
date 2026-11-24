"""
Resolution model for FlowOps AI.

Represents final resolution for a case.
"""

from datetime import datetime
from typing import Optional
from sqlalchemy import String, Text, DateTime, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from backend.models.case import Base


class Resolution(Base):
    """
    Final resolution for a case.
    
    Each case can have at most one final resolution.
    """
    __tablename__ = "resolutions"
    
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(40), ForeignKey("cases.id"), nullable=False, unique=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    verified_by: Mapped[str] = mapped_column(String(120), nullable=False)
    verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    customer_reply_draft: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    
    def __repr__(self) -> str:
        return f"<Resolution(id='{self.id}', case_id='{self.case_id}', verified_by='{self.verified_by}')>"