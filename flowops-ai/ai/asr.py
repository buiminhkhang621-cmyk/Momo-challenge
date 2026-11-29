import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@lru_cache(maxsize=1)
def get_model():
    from faster_whisper import WhisperModel

    device = os.getenv("ASR_DEVICE", "cpu").lower()

    if device not in ("cpu", "cuda", "auto"):
        raise ValueError("ASR_DEVICE must be cpu, cuda or auto")

    compute_type = "float16" if device == "cuda" else "int8"

    return WhisperModel(
        os.getenv("ASR_MODEL", "small"),
        device=device,
        compute_type=compute_type,
        download_root=os.getenv("ASR_CACHE_DIR") or None,
    )


def transcribe_audio(
    audio_path: str,
    meeting_date=None,
) -> dict:

    path = Path(audio_path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Audio file not found: {path}"
        )

    segments, info = get_model().transcribe(
        str(path),
        task="transcribe",
        language=None,  # Multilingual auto-detection
        beam_size=5,
        vad_filter=True,
    )

    items = []

    for segment in segments:
        text = segment.text.strip()

        if not text:
            continue

        items.append({
            "segment_id": len(items) + 1,
            "start_sec": round(segment.start, 2),
            "end_sec": round(segment.end, 2),
            "speaker": None,
            "text": text,
        })

    transcript = " ".join(
        item["text"] for item in items
    )

    if not transcript:
        raise RuntimeError(
            "ASR did not detect speech in the audio"
        )

    return {
        "transcript": transcript,
        "segments": items,
        "provider": "faster-whisper",
        "language": info.language,
        "warnings": [],
    }
