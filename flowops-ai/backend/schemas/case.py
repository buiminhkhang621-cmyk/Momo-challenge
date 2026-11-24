from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class CaseStatus(str, Enum):
    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    PENDING_VERIFICATION = "PENDING_VERIFICATION"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class CasePriority(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class SourceInput(BaseModel):
    source_type: str = Field(..., min_length=1, examples=["complaint"])
    raw_text: str = Field(..., min_length=1, description="Nội dung gốc từ khách hàng/chat/họp")


class CaseCreate(BaseModel):
    title: str = Field(..., min_length=3, max_length=200)
    description: str = Field(..., min_length=5)
    category: str = Field(default="general", min_length=1)
    priority: CasePriority = CasePriority.MEDIUM
    source: Optional[SourceInput] = None


class CaseStatusUpdate(BaseModel):
    status: CaseStatus
    actor: str = Field(..., min_length=1, description="Người thực hiện đổi trạng thái")
    note: Optional[str] = None


class CaseResolveRequest(BaseModel):
    verified_by: str = Field(..., min_length=1)
    resolution_summary: str = Field(..., min_length=5)
    approved_customer_reply: Optional[str] = None
    close_case: bool = True


class CaseResponse(BaseModel):
    case_id: str
    title: str
    description: str
    category: str
    priority: CasePriority
    status: CaseStatus
    created_at: Optional[datetime] = None