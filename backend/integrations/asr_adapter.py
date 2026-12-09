import logging
from backend.services.errors import ServiceValidationError

import importlib
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from backend.services.errors import ServiceValidationError

LABEL_AI_READ_ONLY = "AI_READ_ONLY"
LABEL_HUMAN_REQUIRED = "HUMAN_REQUIRED"
LABEL_NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"

READ_ONLY_KEYWORDS = (
    "tóm tắt",
    "tra cứu",
    "tổng hợp",
    "thống kê",
    "xem lại",
    "gợi ý",
    "soạn nháp",
    "nháp phản hồi",
    "kiểm tra lịch sử",
    "tìm lại",
    "tìm kiếm", 
    "tìm", 
    "search", "recap",
)

logger = logging.getLogger(__name__)


def _text_segments(text: str) -> List[Dict[str, Any]]:
    """User-provided text has no real audio timestamps."""
    return [{
        "segment_id": 1,
        "start_sec": None,
        "end_sec": None,
        "speaker": None,
        "text": text,
    }]


def transcribe_meeting_input(
    *,
    audio_path: Optional[Path],
    transcript_text: Optional[str],
    meeting_date: date,
) -> Dict[str, Any]:

    clean_text = (transcript_text or "").strip()

    # Explicit transcript takes priority over audio.
    if clean_text:
        return {
            "transcript": clean_text,
            "segments": _text_segments(clean_text),
            "asr_provider": "user_provided_transcript",
            "warnings": [],
        }

    if audio_path is None:
        raise ServiceValidationError(
            "Provide an audio file or a real transcript"
        )

    try:
        from ai.asr import transcribe_audio

        output = transcribe_audio(
            str(audio_path),
            meeting_date=meeting_date,
        )

    except Exception as exc:
        logger.exception("Whisper transcription failed")

        raise ServiceValidationError(
            "Whisper ASR failed. Check ASR model, "
            "disk cache, and audio; or provide a transcript."
        ) from exc

    if (
        not isinstance(output, dict)
        or not str(output.get("transcript") or "").strip()
    ):
        raise ServiceValidationError(
            "Whisper did not return a valid transcript"
        )

    return {
        "transcript": output["transcript"].strip(),
        "segments": output.get("segments") or [],
        "asr_provider": output.get(
            "provider", "faster-whisper"
        ),
        "warnings": list(output.get("warnings") or []),
    }


def classify_task_routing(
    task: Dict[str, Any],
    *,
    has_similar_existing_case: bool = False,
) -> Dict[str, Any]:
    """
    Gắn nhãn Task Routing theo đúng quy ước nhóm:
    - AI_READ_ONLY: việc đọc/tra cứu/tóm tắt hoặc đã có case mẫu chỉ cần tham khảo
    - NEEDS_CLARIFICATION: thiếu owner (assignee) hoặc thiếu due_date
    - HUMAN_REQUIRED: việc thực thi/duyệt cụ thể đã rõ thông tin, cần con người phê duyệt & làm
    """
    title = (task.get("title") or "").strip()
    desc = (task.get("description") or "").strip()
    assignee = task.get("assignee")
    due_date = task.get("due_date")
    combined = f"{title} {desc}".lower()

    missing: List[str] = []
    if not assignee:
        missing.append("assignee")
    if not due_date:
        missing.append("due_date")

    if any(kw in combined for kw in READ_ONLY_KEYWORDS):
        label = LABEL_AI_READ_ONLY
        reason = "Tác vụ chỉ đọc/tra cứu hoặc tổng hợp thông tin, AI có thể hỗ trợ trước không cần ghi DB."
    elif missing:
        label = LABEL_NEEDS_CLARIFICATION
        reason = f"Thiếu thông tin căn cứ ({', '.join(missing)}), cần xác nhận bổ sung trước khi duyệt."
    elif has_similar_existing_case:
        label = LABEL_HUMAN_REQUIRED
        reason = "Đã tìm thấy Case tương tự trong ngân hàng Case để tham khảo; cần người phụ trách duyệt và thực thi."
    else:
        label = LABEL_HUMAN_REQUIRED
        reason = "Tác vụ mới cần con người phê duyệt (Human Approval) trước khi tạo Case/Task chính thức."

    return {
        **task,
        "routing_label": label,
        "routing_reason": reason,
        "missing_fields": missing,
    }