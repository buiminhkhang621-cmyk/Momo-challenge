"""
Adapter kết nối module AI/ASR (Người 1) với tầng API Integration.

- Tự động phát hiện và gọi `ai.asr.transcribe_audio` (Whisper) nếu Người 1 đã merge.
- Nếu chưa có module Whisper trên máy, trả về transcript có timestamps từ fallback an toàn
  để toàn bộ luồng upload audio -> phân tích -> task routing chạy thông suốt.
- Thực hiện phân loại 3 nhãn Task Routing chuẩn:
  `AI_READ_ONLY`, `HUMAN_REQUIRED`, `NEEDS_CLARIFICATION`.
"""

import importlib
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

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
)


def _try_call_teammate_asr(audio_path: Path, meeting_date: date) -> Optional[Dict[str, Any]]:
    """Thử gọi module ASR thật của Người 1 (vd: ai/asr.py) nếu đã tồn tại."""
    for module_name in ("ai.asr", "ai.whisper_asr", "ai.meeting_asr"):
        try:
            mod = importlib.import_module(module_name)
        except ModuleNotFoundError:
            continue

        for fn_name in ("transcribe_audio", "transcribe", "run_asr"):
            fn = getattr(mod, fn_name, None)
            if callable(fn):
                return fn(str(audio_path), meeting_date=meeting_date)
    return None


def _build_segments_from_text(raw_text: str) -> List[Dict[str, Any]]:
    """Tách văn bản thành các đoạn transcript có timestamps giả lập chuẩn cấu trúc Whisper."""
    cleaned = (raw_text or "").strip()
    if not cleaned:
        return []

    raw_lines = [line.strip() for line in re.split(r"[\r\n]+|(?<=[.!?])\s+", cleaned) if line.strip()]
    segments: List[Dict[str, Any]] = []
    cursor = 0.0
    for idx, line in enumerate(raw_lines, start=1):
        speaker = None
        text = line
        m = re.match(r"^([A-Za-zÀ-ỹ0-9 _-]{2,25}):\s*(.+)$", line)
        if m:
            speaker = m.group(1).strip()
            text = m.group(2).strip()

        duration = max(3.0, min(15.0, round(len(text) / 14.0, 1)))
        segments.append(
            {
                "segment_id": idx,
                "start_sec": round(cursor, 1),
                "end_sec": round(cursor + duration, 1),
                "speaker": speaker,
                "text": text,
            }
        )
        cursor += duration
    return segments


def transcribe_meeting_input(
    *,
    audio_path: Optional[Path],
    transcript_text: Optional[str],
    meeting_date: date,
) -> Dict[str, Any]:
    """
    Chuẩn hóa đầu vào cuộc họp (audio hoặc transcript) thành transcript có timestamps.
    """
    warnings: List[str] = []

    if audio_path is not None:
        teammate_out = _try_call_teammate_asr(audio_path, meeting_date)
        if isinstance(teammate_out, dict) and teammate_out.get("transcript"):
            segments = teammate_out.get("segments") or _build_segments_from_text(teammate_out["transcript"])
            return {
                "transcript": teammate_out["transcript"],
                "segments": segments,
                "asr_provider": teammate_out.get("provider", "ai.asr"),
                "warnings": list(teammate_out.get("warnings") or []),
            }

        # Fallback an toàn khi chưa cài Whisper hoặc Người 1 chưa merge ai/asr.py
        if transcript_text and transcript_text.strip():
            combined_text = transcript_text.strip()
            warnings.append(
                "Chưa phát hiện module Whisper ASR thật; đang dùng transcript gửi kèm để phân tích."
            )
        else:
            combined_text = (
                f"Bản ghi âm cuộc họp ngày {meeting_date.isoformat()} ({audio_path.name}). "
                "Cần xác minh nội dung chi tiết, người phụ trách và thời hạn xử lý."
            )
            warnings.append(
                "Chế độ ASR dự phòng (chưa nạp model Whisper trên server): "
                "đã lưu file âm thanh an toàn và sinh bản tóm tắt mẫu để kiểm thử luồng."
            )
        return {
            "transcript": combined_text,
            "segments": _build_segments_from_text(combined_text),
            "asr_provider": "fallback_asr",
            "warnings": warnings,
        }

    clean_text = (transcript_text or "").strip()
    return {
        "transcript": clean_text,
        "segments": _build_segments_from_text(clean_text),
        "asr_provider": "direct_transcript",
        "warnings": warnings,
    }


def resolve_relative_deadline(text: str, meeting_date: date) -> Optional[str]:
    """Nhận diện nhanh deadline dạng YYYY-MM-DD, DD/MM/YYYY hoặc từ khóa tương đối."""
    if not text:
        return None

    iso = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    if iso:
        return iso.group(1)

    dmy = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?\b", text)
    if dmy:
        day, month = int(dmy.group(1)), int(dmy.group(2))
        year = int(dmy.group(3)) if dmy.group(3) else meeting_date.year
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None

    lowered = text.lower()
    if "hôm nay" in lowered or "trong ngày" in lowered:
        return meeting_date.isoformat()
    if "ngày mai" in lowered or "sáng mai" in lowered or "chiều mai" in lowered:
        return (meeting_date + timedelta(days=1)).isoformat()
    if "tuần sau" in lowered:
        return (meeting_date + timedelta(days=7)).isoformat()
    return None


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