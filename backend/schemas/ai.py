from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field

from backend.schemas.case import CasePriority


# --- Input từ Frontend gửi sang AI ---
class AIExtractCaseRequest(BaseModel):
    source_type: str = Field(default="complaint", min_length=1)
    raw_text: str = Field(..., min_length=5, description="Nội dung complaint cần phân tích")


class AIExtractTasksRequest(BaseModel):
    case_id: str = Field(..., min_length=1)
    source_type: str = Field(default="meeting_transcript", min_length=1)
    raw_text: str = Field(..., min_length=5)


class AIDraftReplyRequest(BaseModel):
    case_id: str = Field(..., min_length=1)


class AISimilarCasesRequest(BaseModel):
    query_text: str = Field(..., min_length=5)


# --- Khuôn kiểm tra JSON Proposal mà AI Engine trả về ---
class ProposedCase(BaseModel):
    title: str = Field(..., min_length=1)
    description: str = Field(..., min_length=1)
    category: str = "general"
    priority: CasePriority = CasePriority.MEDIUM


class ProposedTask(BaseModel):
    title: str = Field(..., min_length=1)
    assignee: Optional[str] = None
    due_date: Optional[date] = None
    action: Literal["CREATE"] = "CREATE"
    target_task_id: Optional[str] = None
    source_excerpt: Optional[str] = None


class AIExtractCaseProposal(BaseModel):
    proposed_case: ProposedCase
    proposed_tasks: list[ProposedTask] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AIExtractTasksProposal(BaseModel):
    case_id: str
    proposed_tasks: list[ProposedTask] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class AIDraftReplyProposal(BaseModel):
    case_id: str
    resolution_summary: str
    draft_customer_reply: str
