"""Near-real-time microphone transcription (stateless, read-only).

Each upload is one *independently finalized* MediaRecorder clip, not an
arbitrary slice from a continuing WebM stream. Clips are transcribed in order
by the browser. The browser combines transcripts and calls the existing
/api/meetings/analyze endpoint once the meeting ends.
"""
import logging
import re
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from backend.services.errors import ServiceValidationError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/meetings/live", tags=["Live Meeting ASR"])

MAX_CLIP_BYTES = 8 * 1024 * 1024
MAX_CHUNKS = 40
EXTENSIONS = {".webm", ".mp4", ".m4a", ".ogg", ".wav", ".mp3"}
SESSION_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{8,80}$")


def _validate_audio(data: bytes, extension: str) -> None:
    if not data:
        raise ServiceValidationError("Audio clip is empty")
    if len(data) > MAX_CLIP_BYTES:
        raise HTTPException(status_code=413, detail="Audio clip exceeds 8 MB")

    if extension == ".webm":
        valid = data.startswith(b"\x1a\x45\xdf\xa3")  # EBML / WebM header
    elif extension == ".ogg":
        valid = data.startswith(b"OggS")
    elif extension in {".m4a", ".mp4"}:
        valid = len(data) >= 12 and data[4:8] == b"ftyp"
    elif extension == ".wav":
        valid = len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    elif extension == ".mp3":
        valid = data.startswith(b"ID3") or (
            len(data) >= 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0
        )
    else:
        valid = False
    if not valid:
        raise ServiceValidationError("Audio content does not match its file extension")


@router.post("/transcribe")
def transcribe_live_clip(
    session_id: str = Form(...),
    chunk_index: int = Form(..., ge=0, lt=MAX_CHUNKS),
    file: UploadFile = File(...),
):
    """Transcribe a single short clip without persisting audio or modifying SQL."""
    if not SESSION_PATTERN.fullmatch(session_id):
        raise ServiceValidationError("Invalid live session ID")

    extension = Path(file.filename or "").suffix.lower()
    if extension not in EXTENSIONS:
        raise ServiceValidationError("Unsupported clip type: use WebM, MP4, OGG, WAV or MP3")

    try:
        content = file.file.read(MAX_CLIP_BYTES + 1)
    finally:
        file.file.close()
    _validate_audio(content, extension)

    # Close before decoding: PyAV/faster-whisper must be able to open the file on Windows.
    temporary_path: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", suffix=extension, delete=False) as tmp:
            tmp.write(content)
            temporary_path = Path(tmp.name)

        from ai.asr import transcribe_audio
        try:
            result = transcribe_audio(str(temporary_path))
        except RuntimeError as exc:
            # Silence is common during meetings; it is not a fatal ASR error.
            if "did not detect speech" in str(exc).lower():
                result = {"transcript": "", "segments": [], "provider": "faster-whisper",
                          "language": None, "warnings": ["No speech detected in this clip"]}
            else:
                raise
        if not isinstance(result, dict):
            raise RuntimeError("ASR returned invalid output")
    except Exception as exc:
        logger.exception("Live ASR failed for chunk %s", chunk_index)
        raise ServiceValidationError(
            "Live transcription failed; retry this clip or use manual transcript entry"
        ) from exc
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    return {
        "success": True,
        "data": {
            "session_id": session_id,
            "chunk_index": chunk_index,
            "transcript": str(result.get("transcript") or "").strip(),
            "segments": result.get("segments") or [],
            "provider": result.get("provider") or "faster-whisper",
            "language": result.get("language"),
        },
        "warnings": result.get("warnings") or [],
    }
