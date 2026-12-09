"""Regression tests for public demo meeting upload. No network or model download."""

from datetime import date
from pathlib import Path
from io import BytesIO

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.api import meetings
from backend.config import settings
from backend.main import app
from backend.services.errors import ServiceValidationError

WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 100
OGG = b"OggS" + b"\x00" * 100
WAV = b"RIFF\x24\x00\x00\x00WAVE" + b"\x00" * 100
MP3 = b"ID3" + b"\x00" * 100
MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 100


@pytest.mark.parametrize(("ext", "content"), [
    (".wav", WAV), (".mp3", MP3), (".m4a", MP4),
    (".mp4", MP4), (".webm", WEBM), (".ogg", OGG),
])
def test_meeting_accepts_expected_container_header(ext, content):
    meetings._validate_audio_bytes(content, ext)


@pytest.mark.parametrize("ext", [".webm", ".ogg", ".wav", ".mp3", ".mp4"])
def test_meeting_rejects_mismatched_container(ext):
    with pytest.raises(ServiceValidationError):
        meetings._validate_audio_bytes(b"invalid audio contents", ext)


def test_meeting_rejects_empty_and_oversize_file():
    with pytest.raises(ServiceValidationError):
        meetings._validate_audio_bytes(b"", ".webm")
    with pytest.raises(HTTPException) as caught:
        meetings._validate_audio_bytes(WEBM + b"0" * (25 * 1024 * 1024), ".webm")
    assert caught.value.status_code == 413


def stub_extraction(transcript, meeting_date, model_override=None):
    return ({
        "proposed_case": {"title": "Machine A vibration", "description": "Check vibration", "category": "GENERAL", "priority": "MEDIUM"},
        "proposed_tasks": [], "missing_fields": [], "warnings": [],
        "extraction_engines": {"case": "offline", "tasks": "offline"},
    }, [], {"routed_mode": "primary"})


def test_webm_and_ogg_transcript_priority_and_no_saved_file(monkeypatch, tmp_path):
    monkeypatch.setattr(meetings, "_extract_proposals_for_meeting", stub_extraction)
    monkeypatch.setattr(meetings, "_find_similar_cases_in_db", lambda *args, **kwargs: [])
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))

    for ext, data in [("webm", WEBM), ("ogg", OGG)]:
        response = TestClient(app).post(
            "/api/meetings/analyze",
            data={"meeting_date": "2026-12-02", "transcript": "Machine A vibration; Lan will inspect."},
            files={"file": ("recording." + ext, BytesIO(data), "audio/" + ext)},
        )
        assert response.status_code == 200, response.text
        result = response.json()["data"]
        assert result["audio"]["extension"] == "." + ext
        assert result["asr_provider"] == "user_provided_transcript"
        assert result["extraction_engines"]["tasks"] == "offline"
        assert any("NOT transcribed" in w for w in result["analysis_warnings"])
        assert not list(tmp_path.rglob("*." + ext))


def test_audio_only_invokes_whisper_and_cleans_temp_file(monkeypatch, tmp_path):
    monkeypatch.setattr(meetings, "_extract_proposals_for_meeting", stub_extraction)
    monkeypatch.setattr(meetings, "_find_similar_cases_in_db", lambda *args, **kwargs: [])
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    seen_paths = []

    def fake_asr(path, meeting_date=None):
        seen_paths.append(Path(path))
        assert seen_paths[-1].is_file()
        assert meeting_date == date(2026, 12, 2)
        return {"transcript": "Lan will inspect machine A", "segments": [],
                "provider": "test-asr", "warnings": []}

    monkeypatch.setattr("ai.asr.transcribe_audio", fake_asr)
    result = TestClient(app).post(
        "/api/meetings/analyze",
        data={"meeting_date": "2026-12-02"},
        files={"file": ("recording.webm", BytesIO(WEBM), "audio/webm")},
    )
    assert result.status_code == 200, result.text
    assert result.json()["data"]["asr_provider"] == "test-asr"
    assert seen_paths and not seen_paths[0].exists()


def test_meeting_unknown_extension_rejected(monkeypatch):
    result = TestClient(app).post(
        "/api/meetings/analyze",
        files={"file": ("meeting.exe", BytesIO(b"MZ"), "application/octet-stream")},
    )
    assert result.status_code == 400
    assert "không hỗ trợ" in result.json()["error"]["message"]
