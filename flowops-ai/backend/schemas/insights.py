from datetime import date
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field

from backend.schemas.ai import ProposedCase, ProposedTask


# --- Readiness Schemas ---
class ReadinessFlag(BaseModel):
    code: str
    field: str
    severity: Literal["INFO", "WARNING", "CRITICAL"] = "WARNING"
    message: str


class TaskReadinessCheck(BaseModel):
    task_id: Optional[str] = None
    proposal_index: Optional[int] = None
    title: Optional[str] = None
    status: Literal["READY", "NEEDS_CLARIFICATION", "INCOMPLETE", "NOT_APPLICABLE"]
    flags: list[ReadinessFlag] = Field(default_factory=list)


class ReadinessResponse(BaseModel):
    case_id: Optional[str] = None
    readiness_status: Literal["READY", "NEEDS_CLARIFICATION", "INCOMPLETE"]
    task_checks: list[TaskReadinessCheck] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)


class ProposalReadinessRequest(BaseModel):
    proposed_case: Optional[ProposedCase] = None
    proposed_tasks: list[ProposedTask] = Field(default_factory=list)
    raw_text: Optional[str] = None
    case_id: Optional[str] = None


# --- Traceability Schemas ---
class TaskSourceReference(BaseModel):
    source_id: Optional[str] = None
    source_type: Optional[str] = None
    excerpt: Optional[str] = None
    verified: bool = False
    source_created_at: Optional[str] = None


class TaskSourceTraceResponse(BaseModel):
    task_id: str
    case_id: str
    traceability_status: Literal["VERIFIED_EXCERPT", "CASE_LEVEL_ONLY", "NO_SOURCE_LINK"]
    sources: list[TaskSourceReference] = Field(default_factory=list)


# --- Follow-up / Attention Schemas ---
class AttentionItem(BaseModel):
    case_id: str
    task_id: str
    title: str
    assignee: Optional[str] = None
    due_date: Optional[str] = None
    days_left: Optional[int] = None
    flags: list[str] = Field(default_factory=list)
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]


class AttentionSummary(BaseModel):
    overdue: int = 0
    due_soon: int = 0
    missing_assignee: int = 0
    missing_due_date: int = 0


class AttentionResponse(BaseModel):
    as_of: str
    days_ahead: int
    summary: AttentionSummary
    items: list[AttentionItem] = Field(default_factory=list)
    total: int = 0
