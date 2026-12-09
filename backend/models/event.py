"""
Event model for FlowOps AI.

Represents audit event log.
"""

from datetime import datetime
from typing import Optional, Dict, Any
from sqlalchemy import String, DateTime, JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column
from backend.models.case import Base, utc_now


class Event(Base):
    """
    Audit event log.
    
    Records all actions taken on cases and tasks for audit trail.
    """
    __tablename__ = "events"
    
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(40), ForeignKey("cases.id"), nullable=False, index=True)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    
    def __repr__(self) -> str:
        return f"<Event(id='{self.id}', case_id='{self.case_id}', action='{self.action}')>"