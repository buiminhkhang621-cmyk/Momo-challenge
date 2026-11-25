from fastapi import APIRouter

from backend.integrations.mock_ai import (
    mock_draft_reply,
    mock_extract_case,
    mock_extract_tasks,
)
from backend.schemas.ai import (
    AIDraftReplyProposal,
    AIDraftReplyRequest,
    AIExtractCaseProposal,
    AIExtractCaseRequest,
    AIExtractTasksProposal,
    AIExtractTasksRequest,
    AISimilarCasesRequest,
)

router = APIRouter(prefix="/api/ai", tags=["AI"])


@router.post("/extract-case")
def extract_case_proposal(payload: AIExtractCaseRequest):
    proposal = mock_extract_case(
        source_type=payload.source_type,
        raw_text=payload.raw_text,
    )
    return {
        "success": True,
        "data": proposal.model_dump(mode="json"),
        "warnings": proposal.warnings,
        "meta": {"mode": "mock"},
    }


@router.post("/extract-tasks")
def extract_tasks_proposal(payload: AIExtractTasksRequest):
    proposal = mock_extract_tasks(
        case_id=payload.case_id,
        source_type=payload.source_type,
        raw_text=payload.raw_text,
    )
    return {
        "success": True,
        "data": proposal.model_dump(mode="json"),
        "warnings": proposal.warnings,
        "meta": {"mode": "mock"},
    }


@router.post("/draft-reply")
def draft_reply_proposal(payload: AIDraftReplyRequest):
    proposal = mock_draft_reply(case_id=payload.case_id)
    return {
        "success": True,
        "data": proposal.model_dump(mode="json"),
        "warnings": [],
        "meta": {"mode": "mock"},
    }


@router.post("/similar-cases")
def find_similar_cases_proposal(payload: AISimilarCasesRequest):
    return {
        "success": True,
        "data": {
            "query_text": payload.query_text,
            "similar_cases": [],
        },
        "warnings": ["Chế độ Mock AI: Chưa có embeddings vector thực tế"],
        "meta": {"mode": "mock"},
    }
