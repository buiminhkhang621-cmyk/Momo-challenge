from datetime import date
from typing import Optional

from pydantic import BaseModel, Field

from backend.schemas.case import CasePriority


class ReviewedCase(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    description: str = Field(..., min_length=1)
    category: str = Field(default="GENERAL", min_length=1, max_length=80)
    priority: CasePriority = CasePriority.MEDIUM


class ReviewedTask(BaseModel):
    title: str = Field(..., min_length=1, max_length=250)
    description: Optional[str] = None
    assignee: Optional[str] = None
    due_date: Optional[date] = None
    source_excerpt: Optional[str] = Field(default=None, max_length=500)


class ApproveCaseRequest(BaseModel):
    actor: str = Field(..., min_length=1, max_length=120, description="Người duyệt đề xuất")
    reviewed_case: ReviewedCase
    reviewed_tasks: list[ReviewedTask] = Field(default_factory=list)
    source_type: str = Field(
        default="COMPLAINT",
        min_length=1,
        description="COMPLAINT, CHAT, MEETING, FIELD_NOTE, OTHER",
    )
    source_content: str = Field(..., min_length=1, description="Nội dung nguồn ban đầu")


class ApproveTasksRequest(BaseModel):
    actor: str = Field(..., min_length=1, max_length=120, description="Người duyệt đề xuất task")
    source_type: str = Field(
        default="MEETING",
        min_length=1,
        description="COMPLAINT, CHAT, MEETING, FIELD_NOTE, OTHER",
    )
    source_content: str = Field(..., min_length=1, description="Nội dung nguồn bổ sung")
    reviewed_tasks: list[ReviewedTask] = Field(..., min_length=1)
