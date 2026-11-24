"""
Source model for FlowOps AI.

Represents the source of complaint information.
"""

from datetime import datetime
from sqlalchemy import String, Text, DateTime, CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from backend.models.case import Base, utc_now


class Source(Base):
    """
    Source of complaint information.
    
    Represents the original source of a customer complaint.
    """
    __tablename__ = "sources"
    
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(40), ForeignKey("cases.id"), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    
    __table_args__ = (
        CheckConstraint(
            "source_type IN ('COMPLAINT','CHAT','MEETING','FIELD_NOTE','OTHER')",
            name="check_source_type"
        ),
    )
    
    def __repr__(self) -> str:
        return f"<Source(id='{self.id}', case_id='{self.case_id}', type='{self.source_type}')>"