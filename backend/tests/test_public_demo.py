"""Public demo boundaries: no network, models, or private datasets."""
from io import BytesIO
import wave

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from ai.config import get_ai_config
from backend.demo import DemoSafetyMiddleware


def demo_client(*, maximum=1024):
    app = FastAPI()
    calls = []

    @app.post("/api/cases/approve")
    @app.patch("/api/tasks/TASK-1/status")
    @app.post("/api/meetings/live/transcribe")
    def write():
        calls.append("write")
        return {"saved": True}

    @app.post("/api/search/cases")
    def search():
        calls.append("search")
        return {"items": []}

    app.add_middleware(DemoSafetyMiddleware, demo_mode=True, max_body_bytes=maximum)
    app.add_middleware(CORSMiddleware, allow_origins=["https://demo.example"], allow_methods=["*"], allow_headers=["*"])
    return TestClient(app), calls


@pytest.mark.parametrize(("method", "path"), [
    ("POST", "/api/cases/approve"), ("PATCH", "/api/tasks/TASK-1/status"),
    ("POST", "/api/meetings/live/transcribe"), ("POST", "/api/new-write-route"),
    ("POST", "/api/cases/approve/"), ("DELETE", "/api/search/cases"),
])
def test_demo_blocks_writes_before_handlers(method, path):
    client, calls = demo_client()
    response = client.request(method, path, headers={"Origin": "https://demo.example"})
    assert response.status_code == 403
    assert response.headers["access-control-allow-origin"] == "https://demo.example"
    assert response.json()["error"]["code"] == "DEMO_READ_ONLY"
    assert calls == []


def test_demo_allows_read_only_post_and_caps_streamed_body():
    client, calls = demo_client(maximum=100)
    assert client.post("/api/search/cases", json={"query": "machine"}).status_code == 200
    response = client.post("/api/search/cases", content=iter([b"a" * 60, b"b" * 60]))
    assert response.status_code == 413
    assert calls == ["search"]


def test_demo_forces_offline_even_with_configured_key(monkeypatch):
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("AI_MODE", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "test-only-placeholder")
    assert get_ai_config().mode == "offline"
    assert not get_ai_config().is_gemini_ready


def test_demo_rejects_meeting_audio_before_decoding(monkeypatch):
    from backend.config import settings
    from backend.main import app
    monkeypatch.setattr(settings, "demo_mode", True)
    response = TestClient(app).post("/api/meetings/analyze", files={"file": ("clip.wav", BytesIO(b"RIFFxxxxWAVE"), "audio/wav")})
    assert response.status_code == 403


def test_audio_duration_rejected_before_model_load(tmp_path, monkeypatch):
    from ai import asr
    path = tmp_path / "synthetic.wav"
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(16000)
        audio.writeframes(b"\x00\x00" * 16000)
    monkeypatch.setenv("ASR_MAX_AUDIO_SECONDS", "0.25")
    monkeypatch.setattr(asr, "get_model", lambda: pytest.fail("Model loaded before duration validation"))
    with pytest.raises(ValueError, match="duration limit"):
        asr.transcribe_audio(str(path))


def test_api_reads_are_rate_limited_but_probes_remain_available():
    from backend.rate_limit import DemoRateLimitMiddleware
    app = FastAPI()
    app.add_middleware(DemoRateLimitMiddleware, enabled=True, general_limit=1, ai_limit=1, live_limit=1)
    @app.get("/api/cases")
    @app.get("/health")
    def read():
        return {"success": True}
    client = TestClient(app)
    assert client.get("/api/cases").status_code == 200
    assert client.get("/api/cases").status_code == 429
    assert client.get("/health").status_code == 200
