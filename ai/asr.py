import os
import math
import time
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def validate_audio_duration(path: Path) -> None:
    """Bound decoded audio before loading a model, even with missing metadata."""
    import av

    maximum = float(os.getenv("ASR_MAX_AUDIO_SECONDS", "600"))
    if not math.isfinite(maximum) or maximum <= 0:
        raise ValueError("ASR_MAX_AUDIO_SECONDS must be finite and positive")
    deadline = time.monotonic() + 15
    duration = 0.0
    with av.open(str(path), mode="r") as container:
        for frame in container.decode(audio=0):
            if not frame.sample_rate:
                raise ValueError("Audio has no valid sample rate")
            duration += frame.samples / frame.sample_rate
            if duration > maximum:
                raise ValueError("Audio exceeds the configured duration limit")
            if time.monotonic() > deadline:
                raise ValueError("Audio validation exceeded the decode time limit")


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



def _decode_audio_pyav_compat(path: Path, sampling_rate: int = 16000):
    """Fallback gi?i m? audio t??ng th?ch PyAV m?i (?? b? tham s? metadata_errors)."""
    import av
    import numpy as np

    resampler = av.AudioResampler(format="s16", layout="mono", rate=sampling_rate)
    chunks = []
    with av.open(str(path), mode="r") as container:
        for frame in container.decode(audio=0):
            for resampled in resampler.resample(frame):
                chunks.append(resampled.to_ndarray().reshape(-1))
        for resampled in resampler.resample(None):
            chunks.append(resampled.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0


def transcribe_audio(
    audio_path: str,
    meeting_date=None,
) -> dict:

    path = Path(audio_path)

    if not path.is_file():
        raise FileNotFoundError(
            f"Audio file not found: {path}"
        )

    validate_audio_duration(path)

    transcribe_kwargs = {
        "task": "transcribe",
        "language": None,  # Multilingual auto-detection
        "beam_size": 5,
        "vad_filter": True,
    }
    try:
        segments, info = get_model().transcribe(str(path), **transcribe_kwargs)
    except TypeError as exc:
        if "metadata_errors" not in str(exc):
            raise
        audio = _decode_audio_pyav_compat(path)
        segments, info = get_model().transcribe(audio, **transcribe_kwargs)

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
