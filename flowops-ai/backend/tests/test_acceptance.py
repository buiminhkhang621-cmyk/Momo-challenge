"""Member 2 acceptance: search provenance, approvals, follow-up, and API parity."""

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.db.database import get_db
from backend.main import app
from backend.models import Base, Case, Source, Task
from backend.services.incident_search_service import search_incidents
from backend.services.traceability_service import get_task_source_refs


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _fk(conn, record):
        conn.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    with Session() as session:
        yield session
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(db):
    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _seed(db):
    db.add_all([
        Case(id="CASE-A", title="Máy đóng gói A rung", description="Rung mạnh", status="OPEN"),
        Case(id="CASE-B", title="Máy đóng gói B rung", description="Rung mạnh", status="OPEN"),
        Case(id="CASE-C", title="Lỗi lô PKG-104", description="Bao bì rách", status="OPEN"),
        Case(id="CASE-D", title="Lỗi lô PKG-105", description="Bao bì rách", status="OPEN"),
        Source(id="SRC-A", case_id="CASE-A", source_type="MEETING", content="Lan báo máy đóng gói A bị rung mạnh trong ca sáng."),
        Source(id="SRC-B", case_id="CASE-B", source_type="MEETING", content="Máy đóng gói B bị rung mạnh trong ca tối."),
        Source(id="SRC-C", case_id="CASE-C", source_type="FIELD_NOTE", content="Kiểm tra lô PKG-104 phát hiện bao bì rách mép."),
        Source(id="SRC-D", case_id="CASE-D", source_type="FIELD_NOTE", content="Kiểm tra lô PKG-105 phát hiện bao bì rách mép."),
    ])
    db.commit()


def test_exact_machine_id_and_accents(db):
    _seed(db)
    for query in ("máy đóng gói A", "may dong goi A", "Máy A rung"):
        result = search_incidents(db, query_text=query, top_k=5)
        assert [r["case_id"] for r in result["results"]] == ["CASE-A"]
        citation = result["results"][0]["citations"][0]
        assert citation["source_id"] == "SRC-A"
        assert "máy đóng gói A" in citation["excerpt"]
        assert result["results"][0]["relevance_score"] is None


def test_batch_code_exact_match(db):
    _seed(db)
    results = search_incidents(db, query_text="lô PKG-104 bao bì rách", top_k=5)
    assert [r["case_id"] for r in results["results"]] == ["CASE-C"]
    assert results["results"][0]["source_id"] == "SRC-C"


def test_unrelated_source_is_not_claimed_as_evidence(db):
    case = Case(id="CASE-X", title="Máy đóng gói A rung", description="Rung mạnh")
    # Source exists, but says nothing about machine A / vibration.
    source = Source(id="SRC-X", case_id="CASE-X", source_type="MEETING", content="Họp bàn ngân sách quý sau.")
    db.add_all([case, source])
    db.commit()
    result = search_incidents(db, query_text="máy đóng gói A", top_k=3)
    assert len(result["results"]) == 1
    hit = result["results"][0]
    assert hit["source_id"] is None
    assert hit["citations"] == []
    assert hit["excerpt"] is None


def test_traceability_revalidates_source_after_edit(client, db):
    approved = client.post("/api/cases/approve", json={
        "actor": "reviewer", "source_type": "MEETING",
        "source_content": "Lan kiểm tra máy đóng gói A vào ngày 01/12/2026",
        "reviewed_case": {
            "title": "Máy đóng gói A", "description": "Lỗi rung máy A",
            "category": "EQUIPMENT_ISSUE", "priority": "HIGH",
        },
        "reviewed_tasks": [{
            "title": "Kiểm tra máy A", "assignee": "Lan", "due_date": "2026-12-01",
            "source_excerpt": "Lan kiểm tra máy đóng gói A",
        }],
    })
    assert approved.status_code == 201
    result = approved.json()["data"]
    task_id = result["tasks"][0]["task_id"]
    source_id = result["source_id"]
    original = get_task_source_refs(db, task_id=task_id)
    assert original["traceability_status"] == "VERIFIED_EXCERPT"
    db.get(Source, source_id).content = "Lịch họp được chỉnh sửa, câu trích dẫn đã bị xóa."
    db.commit()
    changed = get_task_source_refs(db, task_id=task_id)
    assert changed["traceability_status"] == "CASE_LEVEL_ONLY"
    assert changed["sources"][0]["verified"] is False


def test_analyze_no_write_approval_search_chat_followup(client, db, monkeypatch):
    from backend.api import meetings

    _seed(db)
    original_count = db.query(Case).count()

    # Mock only the extraction inference to keep this independent of Gemini/ASR.
    monkeypatch.setattr(meetings, "_extract_proposals_for_meeting", lambda **kwargs: (
        {
            "proposed_case": {
                "title": "Máy đóng gói A rung mạnh",
                "description": "Rung mạnh từ ca sáng",
                "category": "EQUIPMENT_ISSUE",
                "priority": "HIGH",
            },
            "proposed_tasks": [
                {"title": "Lan kiểm tra máy A", "assignee": "Lan", "due_date": "2026-12-01"},
            ],
            "missing_fields": [],
            "warnings": [],
        }, [], {"routed_mode": "test"},
    ))
    analyzed = client.post("/api/meetings/analyze", data={
        "meeting_date": "2026-11-30",
        "transcript": "Máy đóng gói A rung mạnh. Lan kiểm tra máy A ngày 01/12.",
    })
    assert analyzed.status_code == 200, analyzed.text
    data = analyzed.json()["data"]
    assert db.query(Case).count() == original_count  # read-only until approved
    assert data["similar_existing_cases"][0]["case_id"] == "CASE-A"
    assert data["similar_existing_cases"][0]["source_id"] == "SRC-A"

    approved = client.post("/api/cases/approve", json={
        "actor": "reviewer", "source_type": "MEETING",
        "source_content": "Máy đóng gói A rung mạnh. Lan kiểm tra máy A ngày 01/12.",
        "reviewed_case": data["proposed_case"],
        "reviewed_tasks": [{
            "title": "Lan kiểm tra máy A", "assignee": "Lan", "due_date": "2026-12-01",
            "source_excerpt": "Lan kiểm tra máy A ngày 01/12.",
        }],
    })
    assert approved.status_code == 201, approved.text
    new_id = approved.json()["data"]["case"]["case_id"]
    assert db.query(Case).count() == original_count + 1

    hit = client.post("/api/search/cases", json={"query": "máy đóng gói A", "top_k": 10})
    assert hit.status_code == 200
    items = hit.json()["data"]["items"]
    assert new_id in [item["case_id"] for item in items]
    assert "CASE-B" not in [item["case_id"] for item in items]
    assert all(
        any(source["source_id"] for source in item["sources"])
        for item in items
    )
    chat = client.post("/api/ai/chat", json={"message": "máy đóng gói A"})
    assert chat.status_code == 200
    chat_ids = [c["case_id"] for c in chat.json()["data"]["citations"]]
    assert new_id in chat_ids

    followup = client.get("/api/follow-up/attention?as_of=2026-11-30&days_ahead=2")
    assert followup.status_code == 200
    assert followup.json()["data"]["summary"]["due_soon"] == 1
    assert followup.json()["data"]["total"] == 1


def test_case_id_direct_lookup_returns_real_source(db):
    _seed(db)
    result = search_incidents(db, query_text="CASE-A", top_k=3)
    assert len(result["results"]) == 1
    hit = result["results"][0]
    assert hit["case_id"] == "CASE-A"
    assert hit["source_id"] == "SRC-A"
    assert hit["citations"][0]["match_basis"] == "CASE_ID_REFERENCE"


def test_closed_cases_are_excluded_from_both_followup_endpoints(client, db):
    db.add_all([
        Case(id="CASE-OPEN", title="Open", description="Open case", status="OPEN"),
        Case(id="CASE-CLOSED", title="Closed", description="Closed case", status="CLOSED"),
        Task(id="TASK-OPEN", case_id="CASE-OPEN", title="Open task", assignee="Lan",
             due_date=date(2026, 11, 30), status="TODO"),
        Task(id="TASK-CLOSED", case_id="CASE-CLOSED", title="Closed task", assignee="Huy",
             due_date=date(2026, 11, 29), status="TODO"),
    ])
    db.commit()
    legacy = client.get("/api/follow-up/tasks?reference_date=2026-11-30&due_within_days=2")
    modern = client.get("/api/follow-up/attention?as_of=2026-11-30&days_ahead=2")
    assert legacy.status_code == 200
    assert modern.status_code == 200
    assert legacy.json()["data"]["summary"]["overdue_count"] == 0
    assert legacy.json()["data"]["summary"]["due_soon_count"] == 1
    assert modern.json()["data"]["summary"]["overdue"] == 0
    assert modern.json()["data"]["summary"]["due_soon"] == 1


def test_maintnorm_proxy_benchmark_smoke():
    from pathlib import Path
    from scripts.evaluate_maintnorm_retrieval import load_maintnorm, run
    source = Path(__file__).resolve().parents[2] / "sample_data/retrieval_benchmark/example.norm"
    pairs = load_maintnorm(source, 5)
    assert len(pairs) == 5
    result = run(source, limit=5, k=3)
    assert result["n"] == 5
    assert 0 <= result["hit_at_k"] <= 1
    assert result["retrieval_method"] == "lexical"
    assert "Diagnostic only" in result["caveat"]


def test_manual_qrels_benchmark_smoke():
    from pathlib import Path
    from scripts.evaluate_incident_qrels import evaluate
    root = Path(__file__).resolve().parents[2] / "sample_data/retrieval_benchmark"
    result = evaluate(root / "labelled_cases.jsonl", root / "labelled_queries.jsonl", k=1)
    assert result["cases"] == 4
    assert result["queries"] == 4
    assert result["precision_at_k"] == 1.0
    assert result["citation_integrity_rate"] == 1.0
