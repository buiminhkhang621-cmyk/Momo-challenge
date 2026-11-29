"""FlowOps MVP E2E (transcript only; no real ASR/model call)."""
from datetime import date, timedelta
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.main import app
from backend.db.database import get_db
from backend.models import Base


def test_meeting_approval_search_followup(monkeypatch):
    monkeypatch.setenv("AI_MODE", "offline")
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def foreign_keys(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)

    def override_db():
        with SessionLocal() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            today = date.today()
            transcript = (
                "Dây chuyền A làm rách thùng carton. "
                "Lan kiểm tra máy đóng gói A ngày mai. "
                "Huy kiểm tra lô PKG-104, chưa có deadline."
            )
            analysis = client.post("/api/meetings/analyze", data={
                "meeting_date": today.isoformat(), "transcript": transcript,
            })
            assert analysis.status_code == 200, analysis.text
            assert analysis.json()["data"]["requires_human_approval"]
            assert client.get("/api/cases").json()["data"]["total"] == 0
            assert client.get("/api/tasks").json()["data"]["total"] == 0

            reviewed_case = {
                "title": "Dây chuyền A làm rách thùng carton",
                "description": "Sự cố xảy ra tại máy đóng gói A",
                "category": "PACKAGING_DEFECT", "priority": "HIGH",
            }
            tasks = [
                {"title": "Kiểm tra máy A", "assignee": "Lan", "due_date": (today + timedelta(days=1)).isoformat()},
                {"title": "Kiểm tra lô PKG-104", "assignee": "Huy", "due_date": None},
            ]
            readiness = client.post("/api/readiness/check", json={
                "title": reviewed_case["title"], "description": reviewed_case["description"],
                "tasks": tasks, "source_content": transcript,
            })
            assert readiness.status_code == 200
            assert "tasks[1].due_date" in readiness.json()["data"]["missing_fields"]

            approved = client.post("/api/cases/approve", json={
                "actor": "Demo reviewer", "reviewed_case": reviewed_case,
                "reviewed_tasks": tasks, "source_type": "MEETING", "source_content": transcript,
            })
            assert approved.status_code == 201, approved.text
            case_id = approved.json()["data"]["case"]["case_id"]
            assert client.get("/api/cases").json()["data"]["total"] == 1
            assert client.get(f"/api/tasks?case_id={case_id}").json()["data"]["total"] == 2

            detail = client.get(f"/api/cases/{case_id}")
            assert detail.status_code == 200
            assert detail.json()["data"]["sources"][0]["content"] == transcript

            search = client.post("/api/search/cases", json={
                "query": "rách thùng carton dây chuyền A", "top_k": 5,
            })
            assert search.status_code == 200, search.text
            hits = [h for h in search.json()["data"]["items"] if h["case_id"] == case_id]
            assert hits and hits[0]["sources"]

            followup = client.get("/api/follow-up/tasks", params={
                "due_within_days": 2, "reference_date": today.isoformat(),
            })
            assert followup.status_code == 200
            summary = followup.json()["data"]["summary"]
            assert summary["due_soon_count"] == 1
            assert summary["missing_deadline_count"] == 1
    finally:
        app.dependency_overrides.pop(get_db, None)
        Base.metadata.drop_all(engine)
        engine.dispose()
