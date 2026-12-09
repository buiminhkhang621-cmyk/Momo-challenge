"""Deployment guards/regressions: no external network, model or real cloud needed."""
import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

from backend.config import Settings
from backend.rate_limit import DemoRateLimitMiddleware


ROOT = Path(__file__).resolve().parents[2]


def test_cors_origins_env_format():
    configured = Settings(cors_origins="https://flowops.vercel.app/, https://flowops-demo.vercel.app")
    assert configured.cors_origin_list == [
        "https://flowops.vercel.app", "https://flowops-demo.vercel.app"
    ]


def test_production_database_path_and_idempotent_bootstrap(tmp_path):
    location = tmp_path / "persistent" / "flowops.db"
    env = {**os.environ, "DATABASE_PATH": str(location), "SEED_DEMO_DATA": "false"}
    command = [sys.executable, "-m", "backend.db.bootstrap"]
    for _ in range(2):
        completed = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                   text=True, timeout=30, check=True)
        assert "schema ready" in completed.stdout
    assert location.exists()
    # Verify the bootstrap created a real Case table.
    assert "cases" in subprocess.check_output(
        [sys.executable, "-c", "from backend.db.database import engine; "
         "from sqlalchemy import inspect; print(inspect(engine).get_table_names())"],
        cwd=ROOT, env=env, text=True, timeout=30
    )


def _rate_limited_app():
    app = FastAPI()
    app.add_middleware(
        DemoRateLimitMiddleware, enabled=True,
        general_limit=5, ai_limit=1, live_limit=2, heavy_concurrency=1,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://flowops.vercel.app"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.post("/api/ai/chat")
    def chat():
        return {"success": True}

    @app.get("/health")
    def health():
        return {"success": True}

    return app


def test_rate_limit_returns_cors_and_retry_after():
    client = TestClient(_rate_limited_app())
    origin = {"Origin": "https://flowops.vercel.app"}
    assert client.post("/api/ai/chat", headers=origin).status_code == 200
    limited = client.post("/api/ai/chat", headers=origin)
    assert limited.status_code == 429
    assert limited.headers.get("access-control-allow-origin") == origin["Origin"]
    assert int(limited.headers["retry-after"]) >= 1
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
    assert client.get("/health").status_code == 200


def test_cors_preflight_not_rate_limited():
    client = TestClient(_rate_limited_app())
    headers = {
        "Origin": "https://flowops.vercel.app",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    }
    for _ in range(10):
        result = client.options("/api/ai/chat", headers=headers)
        assert result.status_code == 200
        assert result.headers.get("access-control-allow-origin") == headers["Origin"]


def test_frontend_deploy_file_is_static_spa_and_no_secret():
    config = json.loads((ROOT / "frontend" / "vercel.json").read_text())
    assert config["rewrites"][0]["destination"] == "/index.html"
    assert not ("GEMINI_API_KEY" in json.dumps(config))
    assert (ROOT / "frontend" / ".env.example").exists()


def test_dockerfile_bootstrap_and_single_worker():
    text = (ROOT / "Dockerfile").read_text()
    assert "backend.db.bootstrap" in text
    assert "--workers 1" in text
    assert "backend.db.init_db" not in text
