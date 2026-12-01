"""Live ASR contract tests. No actual Whisper model/download required."""
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)
SESSION = uuid4().hex
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 180


def request_clip(blob=WEBM, name="chunk.webm", index="0", session_id=SESSION):
    return client.post(
        "/api/meetings/live/transcribe",
        data={"session_id": session_id, "chunk_index": index},
        files={"file": (name, blob, "audio/webm")},
    )


def test_live_clip_returns_real_text_and_deletes_temp(monkeypatch):
    paths = []
    def fake_asr(path):
        paths.append(Path(path))
        assert paths[-1].is_file()
        return {"transcript": "Máy đóng gói A rung bất thường.",
                "segments": [{"text": "Máy đóng gói A rung bất thường.",
                              "start_sec": 0.0, "end_sec": 2.4}],
                "provider": "test-whisper", "language": "vi", "warnings": []}
    monkeypatch.setattr("ai.asr.transcribe_audio", fake_asr)
    result = request_clip(index="2")
    assert result.status_code == 200, result.text
    data = result.json()["data"]
    assert data["chunk_index"] == 2
    assert data["transcript"].startswith("Máy đóng gói")
    assert data["language"] == "vi"
    assert paths and not paths[0].exists()


def test_silent_clip_is_allowed(monkeypatch):
    def silent(_path):
        raise RuntimeError("ASR did not detect speech in the audio")
    monkeypatch.setattr("ai.asr.transcribe_audio", silent)
    response = request_clip()
    assert response.status_code == 200
    assert response.json()["data"]["transcript"] == ""
    assert response.json()["warnings"]


def test_reject_incorrect_audio_header():
    response = request_clip(b"not real audio")
    assert response.status_code == 400


def test_reject_unsupported_extension():
    assert request_clip(name="clip.exe").status_code == 400


def test_reject_oversize():
    response = request_clip(WEBM + b"x" * (8 * 1024 * 1024))
    assert response.status_code == 413


def test_reject_invalid_session_and_index():
    assert request_clip(session_id="bad").status_code == 400
    assert request_clip(index="-1").status_code == 422
    assert request_clip(index="40").status_code == 422


def test_asr_error_is_not_faked(monkeypatch):
    def failing(_path):
        raise OSError("ASR broken")
    monkeypatch.setattr("ai.asr.transcribe_audio", failing)
    result = request_clip()
    assert result.status_code == 400
    assert "failed" in result.json()["error"]["message"].lower()
