import uuid
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai.config import AIConfig
from ai.engine import FlowOpsAIEngine
from backend.config import settings
from backend.db.database import get_db
from backend.integrations.ai_router import ai_router
from backend.integrations.asr_adapter import (
    LABEL_AI_READ_ONLY,
    LABEL_HUMAN_REQUIRED,
    LABEL_NEEDS_CLARIFICATION,
    classify_task_routing,
    transcribe_meeting_input,
)
from backend.models.case import Case
from backend.services.incident_search_service import search_incidents
from backend.services.errors import ServiceValidationError
from backend.services.ai_task_executor import execute_safe_task

router = APIRouter(prefix="/api/meetings", tags=["Meetings & ASR"])

ALLOWED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".mp4", ".webm", ".ogg"}
MAX_AUDIO_SIZE_BYTES = 25 * 1024 * 1024  # 25 MB


def _parse_meeting_date(raw: Optional[str]) -> date:
    if not raw or not raw.strip():
        return date.today()
    try:
        return date.fromisoformat(raw.strip())
    except ValueError as exc:
        raise ServiceValidationError(
            "meeting_date không đúng định dạng YYYY-MM-DD (ví dụ: 2026-11-28)"
        ) from exc


def _validate_audio_bytes(content: bytes, ext: str) -> None:
    if len(content) == 0:
        raise ServiceValidationError("File âm thanh rỗng")
    if len(content) > MAX_AUDIO_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="Audio recording exceeds 25 MB. Upload a smaller file or paste a transcript.")

    if ext == ".wav":
        if not (len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WAVE"):
            raise ServiceValidationError("Nội dung file không đúng định dạng WAV")
    elif ext == ".mp3":
        is_id3 = content.startswith(b"ID3")
        is_frame_sync = len(content) >= 2 and content[0] == 0xFF and (content[1] & 0xE0) == 0xE0
        if not (is_id3 or is_frame_sync):
            raise ServiceValidationError("Nội dung file không đúng định dạng MP3")
    elif ext == ".webm":
        # EBML container marker; decoding/codec verification is done by PyAV.
        if not content.startswith(b"\x1a\x45\xdf\xa3"):
            raise ServiceValidationError("Nội dung file không đúng định dạng WebM")
    elif ext == ".ogg":
        if not content.startswith(b"OggS"):
            raise ServiceValidationError("Nội dung file không đúng định dạng OGG")
    elif ext in {".m4a", ".mp4"}:
        if not (len(content) >= 12 and content[4:8] == b"ftyp"):
            raise ServiceValidationError(f"Nội dung file không đúng định dạng {ext.upper()}")
    else:
        raise ServiceValidationError(f"Phần mở rộng âm thanh không được hỗ trợ: {ext}")


def _find_similar_cases_in_db(db: Session, query_text: str, top_k: int = 3) -> List[Dict[str, Any]]:
    """Use the same grounded retrieval as AI Chat and /api/search/cases.

    Keep the legacy meeting response keys for frontend compatibility.
    `match_score` is null because lexical rank is not calibrated similarity.
    """
    result = search_incidents(db, query_text=query_text, top_k=top_k)
    items = []
    for hit in result["results"]:
        case = db.get(Case, hit["case_id"])
        items.append({
            "case_id": hit["case_id"],
            "title": hit["title"],
            "status": hit["status"],
            "priority": case.priority if case else None,
            "match_score": None,
            "source_id": hit["source_id"],
            "excerpt": hit["excerpt"],
            "sources": hit["citations"],
        })
    return items



def _extract_proposals_for_meeting(
    transcript: str,
    meeting_date: date,
    model_override: Optional[str] = None,
):
    def _build(engine):
        case_response = engine.propose_case_for_backend(
            "meeting_transcript",
            transcript,
            reference_date=meeting_date,
        )
        case = case_response["proposal"]

        task_response = engine.propose_tasks_for_backend(
            case_id="",
            source_type="meeting_transcript",
            raw_text=transcript,
            reference_date=meeting_date,
        )
        tasks = task_response["proposal"]

        return {
            "extraction_engines": {
                "case": (case_response.get("meta") or {}).get("engine", "unknown"),
                "tasks": (task_response.get("meta") or {}).get("engine", "unknown"),
            },
            "proposed_case": case["proposed_case"],
            "proposed_tasks": tasks["proposed_tasks"],
            "missing_fields": list(dict.fromkeys(
                case["missing_fields"] + tasks["missing_fields"]
            )),
            "warnings": list(dict.fromkeys(
                case["warnings"] + tasks["warnings"]
            )),
        }

    def _primary():
        return _build(FlowOpsAIEngine())

    def _fallback():
        return _build(FlowOpsAIEngine(AIConfig(mode="offline")))

    return ai_router.execute(
        skill="task_routing",
        primary_fn=_primary,
        fallback_fn=_fallback,
        model_override=model_override,
    )


@router.post("/analyze")
def analyze_meeting_record(
    meeting_date: Optional[str] = Form(default=None),
    transcript: Optional[str] = Form(default=None),
    case_id: Optional[str] = Form(default=None),
    model_override: Optional[str] = Form(default=None),
    file: Optional[UploadFile] = File(default=None),
    db: Session = Depends(get_db),
):
    """
    Endpoint chính cho luồng cuộc họp:
    1. Nhận file audio (.wav/.mp3/.m4a/.mp4/.webm/.ogg) hoặc transcript + ngày họp.
    2. Chạy ASR (Whisper của Người 1 hoặc fallback) -> transcript có timestamps.
    3. Tra cứu nhanh ngân hàng Case có sẵn (phần dễ) + trích xuất Case/Task proposals.
    4. Gắn nhãn Task Routing: AI_READ_ONLY / HUMAN_REQUIRED / NEEDS_CLARIFICATION.
    5. Không tự ghi DB; trả proposal để duyệt qua /api/cases/approve.
    """
    parsed_date = _parse_meeting_date(meeting_date)
    clean_transcript = (transcript or "").strip() or None
    has_file = file is not None and bool(getattr(file, "filename", None)) and file.filename.strip() != ""

    if not has_file and not clean_transcript:
        raise ServiceValidationError("Cần cung cấp audio (.wav/.mp3/.m4a/.mp4/.webm/.ogg) hoặc transcript")

    saved_audio_path: Optional[Path] = None
    audio_meta: Optional[Dict[str, Any]] = None
    input_warnings: List[str] = []

    if has_file:
        if settings.demo_mode:
            raise HTTPException(status_code=403, detail="Audio is disabled in the public demo. Paste a fictional transcript instead.")
        raw_name = file.filename.strip()
        ext = Path(raw_name).suffix.lower()
        if ext not in ALLOWED_AUDIO_EXTENSIONS:
            raise ServiceValidationError(
                f"Định dạng audio '{ext}' không hỗ trợ. Dùng .wav, .mp3, .m4a, .mp4, .webm hoặc .ogg"
            )
        content = file.file.read(MAX_AUDIO_SIZE_BYTES + 1)
        _validate_audio_bytes(content, ext)

        audio_id = f"AUD-{uuid.uuid4().hex[:12]}"
        # Transcript has priority. Do not persist/upload-decode unused audio.
        # Preserve the original audio metadata for compatibility with clients.
        if clean_transcript:
            input_warnings.append(
                "A transcript and audio file were both provided; the supplied "
                "transcript was used and the audio was NOT transcribed."
            )
        else:
            audio_dir = Path(settings.upload_dir) / "audio"
            audio_dir.mkdir(parents=True, exist_ok=True)
            saved_audio_path = audio_dir / f"{audio_id}{ext}"
            saved_audio_path.write_bytes(content)
        audio_meta = {
            "audio_id": audio_id,
            "original_filename": raw_name,
            "extension": ext,
            "size_bytes": len(content),
        }

    # Bước 1: ASR qua Safe Router. The local audio file is ephemeral:
    # always delete it after ASR, including if transcription failed.
    try:
        asr_result, asr_router_warnings, asr_meta = ai_router.execute(
            skill="asr_meeting",
            primary_fn=lambda: transcribe_meeting_input(
                audio_path=saved_audio_path,
                transcript_text=clean_transcript,
                meeting_date=parsed_date,
            ),
            fallback_fn=lambda: transcribe_meeting_input(
                audio_path=None,
                transcript_text=clean_transcript,
                meeting_date=parsed_date,
            ),
        )
    finally:
        if saved_audio_path is not None:
            saved_audio_path.unlink(missing_ok=True)

    full_transcript, truncate_warnings = ai_router.sanitize_input(
        "task_routing", asr_result["transcript"]
    )

    # Bước 2: Trích xuất Case/Tasks trước, để không tìm kiếm bằng nguyên
    # transcript nhiều chủ đề (dễ trả Case không liên quan).
    proposal_data, route_warnings, route_meta = _extract_proposals_for_meeting(
        transcript=full_transcript,
        meeting_date=parsed_date,
        model_override=model_override,
    )

    # Bước 3: Truy xuất case có thể liên quan, chỉ để người dùng xem xét.
    case_proposal = proposal_data.get("proposed_case") or {}
    search_query = (case_proposal.get("title") or "").strip()
    if not search_query:
        search_query = full_transcript[:500]
    similar_cases = _find_similar_cases_in_db(db, search_query, top_k=3)
    has_similar = bool(similar_cases)

    # Bước 4: Bổ sung deadline tương đối + gắn nhãn Task Routing chuẩn
    routed_tasks: List[Dict[str, Any]] = []
    for raw_task in proposal_data.get("proposed_tasks", []):
        task_copy = dict(raw_task)
        routed_tasks.append(
            classify_task_routing(task_copy, has_similar_existing_case=has_similar)
        )

    labels_summary = {
        LABEL_AI_READ_ONLY: sum(1 for t in routed_tasks if t["routing_label"] == LABEL_AI_READ_ONLY),
        LABEL_HUMAN_REQUIRED: sum(1 for t in routed_tasks if t["routing_label"] == LABEL_HUMAN_REQUIRED),
        LABEL_NEEDS_CLARIFICATION: sum(
            1 for t in routed_tasks if t["routing_label"] == LABEL_NEEDS_CLARIFICATION
        ),
    }

    # Step 5: Execute safe, read-only AI tasks
    ai_completed: List[Dict[str, Any]] = []

    for task in routed_tasks:
        if task.get("routing_label") != LABEL_AI_READ_ONLY:
            continue

        try:
            result = execute_safe_task(
                db,
                task=task,
                transcript=full_transcript,
                all_tasks=routed_tasks,
            )
            ai_completed.append(result)

        except Exception:
            ai_completed.append({
                "task_title": task.get("title"),
                "status": "FAILED",
                "reason": "Safe tool execution failed",
            })

    all_warnings = (
        input_warnings
        + list(asr_result.get("warnings") or [])
        + asr_router_warnings
        + truncate_warnings
        + route_warnings
        + list(proposal_data.get("warnings") or [])
    )

    return {
        "success": True,
        "data": {
            "meeting_date": parsed_date.isoformat(),
            "case_id": case_id,
            "audio": audio_meta,
            "transcript": full_transcript,
            "transcript_segments": asr_result.get("segments", []),
            "asr_provider": asr_result.get("asr_provider"),
            "extraction_engines": proposal_data.get("extraction_engines") or {},
            "analysis_warnings": all_warnings,
            "similar_existing_cases": similar_cases,
            "routing_recommendation": (
                "ATTACH_OR_REVIEW_EXISTING_CASE" if has_similar else "CREATE_NEW_CASE_AFTER_APPROVAL"
            ),
            "proposed_case": proposal_data.get("proposed_case"),
            "proposed_tasks": routed_tasks,
            "routing_summary": labels_summary,
            "ai_completed": ai_completed,
            "requires_human_approval": True,
        },
        "warnings": all_warnings,
        "meta": {
            "asr": {**asr_meta, "provider": asr_result.get("asr_provider")},
            "routing": route_meta,
        },
    }


class TaskClassifyItem(BaseModel):
    title: str = Field(..., min_length=1)
    description: Optional[str] = None
    assignee: Optional[str] = None
    due_date: Optional[str] = None


class ClassifyTasksRequest(BaseModel):
    tasks: List[TaskClassifyItem] = Field(..., min_length=1)
    has_similar_existing_case: bool = False


@router.post("/classify-tasks")
def classify_tasks_endpoint(payload: ClassifyTasksRequest):
    """Skill chuyên dụng: gắn nhãn AI_READ_ONLY / HUMAN_REQUIRED / NEEDS_CLARIFICATION."""
    classified = [
        classify_task_routing(
            item.model_dump(),
            has_similar_existing_case=payload.has_similar_existing_case,
        )
        for item in payload.tasks
    ]
    return {
        "success": True,
        "data": {
            "items": classified,
            "labels": [item["routing_label"] for item in classified],
        },
        "warnings": [],
        "meta": {"skill": "task_routing", "routed_mode": "primary"},
    }
