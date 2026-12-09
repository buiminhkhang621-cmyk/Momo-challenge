from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class TaskStatus(str, Enum):
    TODO = "TODO"
    IN_PROGRESS = "IN_PROGRESS"
    DONE = "DONE"


class TaskCreate(BaseModel):
    case_id: str = Field(..., min_length=1, description="Mã Case liên kết")
    title: str = Field(..., min_length=1, max_length=250)
    description: Optional[str] = None
    assignee: Optional[str] = None
    due_date: Optional[date] = None


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=250)
    description: Optional[str] = None
    assignee: Optional[str] = None
    due_date: Optional[date] = None


class TaskStatusUpdate(BaseModel):
    status: TaskStatus
    actor: str = Field(..., min_length=1, max_length=120, description="Người thực hiện đổi trạng thái")


class TaskResponse(BaseModel):
    task_id: str
    case_id: str
    title: str
    description: Optional[str] = None
    assignee: Optional[str] = None
    due_date: Optional[date] = None
    status: TaskStatus
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
