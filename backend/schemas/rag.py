from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


class IncidentSearchRequest(BaseModel):
    query_text: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=3, ge=1, le=5)
    status_filter: Optional[str] = None


class IncidentSearchResult(BaseModel):
    case_id: str
    title: str
    status: str
    source_id: Optional[str] = None
    source_type: Optional[str] = None
    excerpt: Optional[str] = None
    task_ids: list[str] = Field(default_factory=list)
    relevance_score: Optional[float] = None


class IncidentSearchResponse(BaseModel):
    query_text: str
    retrieval_method: str = "lexical"
    results: list[IncidentSearchResult] = Field(default_factory=list)
    total: int = 0


class RAGCitation(BaseModel):
    case_id: str
    source_id: Optional[str] = None
    excerpt: str


class AskIncidentsRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    top_k: int = Field(default=3, ge=1, le=5)


class AskIncidentsResponse(BaseModel):
    answer: str
    citations: list[RAGCitation] = Field(default_factory=list)
