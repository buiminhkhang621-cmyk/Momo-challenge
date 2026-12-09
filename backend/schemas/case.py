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
    source_type: str = Field(
        ...,
        min_length=1,
        examples=["COMPLAINT"],
        description="Một trong: COMPLAINT, CHAT, MEETING, FIELD_NOTE, OTHER",
    )
    raw_text: str = Field(..., min_length=1, description="Nội dung gốc từ khách hàng/chat/họp")


class CaseCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    description: str = Field(..., min_length=1)
    category: str = Field(default="GENERAL", min_length=1, max_length=80)
    priority: CasePriority = CasePriority.MEDIUM
    source: Optional[SourceInput] = None


class CaseUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=250)
    description: Optional[str] = Field(default=None, min_length=1)
    category: Optional[str] = Field(default=None, min_length=1, max_length=80)
    priority: Optional[CasePriority] = None


class CaseStatusUpdate(BaseModel):
    status: CaseStatus
    actor: str = Field(..., min_length=1, max_length=120, description="Người thực hiện đổi trạng thái")
    closure_confirmed: bool = Field(
        default=False,
        description="Bắt buộc True khi chuyển trạng thái từ RESOLVED sang CLOSED",
    )
    note: Optional[str] = None


class CaseResolveRequest(BaseModel):
    verified_by: str = Field(..., min_length=1, max_length=120)
    resolution_summary: str = Field(..., min_length=1, max_length=10000)
    approved_customer_reply: Optional[str] = Field(default=None, max_length=10000)
    close_case: bool = False


class CaseResponse(BaseModel):
    case_id: str
    title: str
    description: str
    category: str
    priority: CasePriority
    status: CaseStatus
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None