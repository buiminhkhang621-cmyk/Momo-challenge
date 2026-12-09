"""
End-to-End Integration Tests cho luồng mới:
Audio Upload/ASR -> Meeting Analysis & Task Routing -> Human Approval ->
RAG Search (Source Traceability) -> Readiness Check -> Follow-up -> AI Chat -> Paid API Guard.
"""

import io
import shutil
import unittest
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.config import settings
from backend.db.database import get_db
from backend.main import app
from backend.models import Base

test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(test_engine, "connect")
def _enable_fk(dbapi_connection, _):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(
    bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False
)


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


def _valid_wav_bytes() -> bytes:
    """Tạo header WAV hợp lệ tối thiểu để test upload audio."""
    return b"RIFF\x24\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00\x40\x1f\x00\x00\x80\x3e\x00\x00\x02\x00\x10\x00data\x00\x00\x00\x00"


class TestNewIntegrationPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.dependency_overrides[get_db] = _override_get_db
        cls.client = TestClient(app)
        cls.test_upload_dir = Path("test_uploads_pipeline")
        cls.test_upload_dir.mkdir(parents=True, exist_ok=True)
        cls.orig_upload_dir = settings.upload_dir
        settings.upload_dir = str(cls.test_upload_dir)

    @classmethod
    def tearDownClass(cls):
        app.dependency_overrides.clear()
        settings.upload_dir = cls.orig_upload_dir
        if cls.test_upload_dir.exists():
            shutil.rmtree(cls.test_upload_dir, ignore_errors=True)

    def setUp(self):
        Base.metadata.create_all(bind=test_engine)

    def tearDown(self):
        Base.metadata.drop_all(bind=test_engine)

    def test_01_upload_audio_analyze_meeting_and_routing_labels(self):
        res = self.client.post(
            "/api/meetings/analyze",
            data={
                "meeting_date": "2026-11-28",
                "transcript": "Quản lý: Lan kiểm tra máy đóng gói A trước ngày mai nhé.\nHuy: Tóm tắt lịch sử lỗi tuần trước.",
            },
            files={"file": ("hop_sang.wav", io.BytesIO(_valid_wav_bytes()), "audio/wav")},
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["success"])
        data = body["data"]
        self.assertEqual(data["meeting_date"], "2026-11-28")
        self.assertIsNotNone(data["audio"])
        self.assertTrue(len(data["transcript_segments"]) >= 1)
        self.assertTrue(data["requires_human_approval"])
        self.assertIn("AI_READ_ONLY", data["routing_summary"])
        self.assertIn("HUMAN_REQUIRED", data["routing_summary"])
        self.assertIn("NEEDS_CLARIFICATION", data["routing_summary"])

    def test_02_reject_invalid_audio_file(self):
        bad_res = self.client.post(
            "/api/meetings/analyze",
            data={"meeting_date": "2026-11-28"},
            files={"file": ("fake.wav", io.BytesIO(b"not-a-wav-file"), "audio/wav")},
        )
        self.assertEqual(bad_res.status_code, 400)
        self.assertEqual(bad_res.json()["error"]["code"], "VALIDATION_ERROR")

    def test_03_classify_tasks_three_labels(self):
        res = self.client.post(
            "/api/meetings/classify-tasks",
            json={
                "tasks": [
                    {"title": "Tóm tắt biên bản cuộc họp tuần", "assignee": "Lan", "due_date": "2026-11-29"},
                    {"title": "Sửa cảm biến máy dán mép", "assignee": "Huy", "due_date": "2026-11-29"},
                    {"title": "Kiểm tra lô hàng tồn kho"},
                ]
            },
        )
        self.assertEqual(res.status_code, 200)
        labels = res.json()["data"]["labels"]
        self.assertEqual(labels, ["AI_READ_ONLY", "HUMAN_REQUIRED", "NEEDS_CLARIFICATION"])

    def test_04_paid_api_guard_blocks_paid_model_and_falls_back(self):
        res = self.client.post(
            "/api/meetings/analyze",
            data={
                "meeting_date": "2026-11-28",
                "transcript": "Lô hàng PKG-500 bị rách vỏ thùng, cần kiểm tra gấp.",
                "model_override": "gpt-4o",
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["meta"]["routing"]["routed_mode"], "fallback")
        self.assertEqual(body["meta"]["routing"]["fallback_reason"], "PaidAPIBlockedError")
        self.assertTrue(any("trả phí" in w.lower() for w in body["warnings"]))

    def test_05_end_to_end_approval_search_readiness_followup_chat(self):
        today = date.today()
        overdue_day = (today - timedelta(days=2)).isoformat()
        soon_day = (today + timedelta(days=1)).isoformat()

        # 1. Human Approval tạo Case + Tasks + Source
        appr = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Quản lý xưởng",
                "reviewed_case": {
                    "title": "Rách thùng carton dây chuyền A",
                    "description": "Khách hàng báo 12 thùng bị rách mép dán.",
                    "category": "PACKAGING_DEFECT",
                    "priority": "HIGH",
                },
                "reviewed_tasks": [
                    {"title": "Kiểm tra thanh nhiệt máy A", "assignee": "Lan", "due_date": overdue_day},
                    {"title": "Thay cuộn băng keo mới", "assignee": "Huy", "due_date": soon_day},
                    {"title": "Tổng hợp báo cáo lô hàng"},
                ],
                "source_type": "MEETING",
                "source_content": "Cuộc họp sáng: dây chuyền A bị rách 12 thùng carton.",
            },
        )
        self.assertEqual(appr.status_code, 201)
        case_id = appr.json()["data"]["case"]["case_id"]

        # 2. Internal RAG/SQLite Search kèm Source Traceability
        search_res = self.client.post(
            "/api/search/cases",
            json={"query": "rách thùng carton dây chuyền A", "top_k": 5},
        )
        self.assertEqual(search_res.status_code, 200)
        items = search_res.json()["data"]["items"]
        self.assertGreaterEqual(len(items), 1)
        self.assertEqual(items[0]["case_id"], case_id)
        self.assertGreaterEqual(len(items[0]["sources"]), 1)

        # 3. External Web Search skill (an toàn không tốn phí)
        web_res = self.client.post(
            "/api/tools/web-search",
            json={"query": "quy trình kiểm tra thanh nhiệt máy đóng gói", "provider": "google_cse"},
        )
        self.assertEqual(web_res.status_code, 200)
        self.assertGreaterEqual(len(web_res.json()["data"]["results"]), 1)

        # 4. Readiness Check phát hiện thiếu assignee/deadline/evidence
        rd_res = self.client.get(f"/api/cases/{case_id}/readiness")
        self.assertEqual(rd_res.status_code, 200)
        rd = rd_res.json()["data"]
        self.assertEqual(rd["readiness_status"], "NEEDS_CLARIFICATION")
        self.assertIn("evidences", rd["missing_fields"])
        self.assertIn("task.assignee", rd["missing_fields"])

        # 5. Follow-up Tasks phát hiện đúng 1 overdue, 1 due_soon, 1 missing_deadline
        fu_res = self.client.get("/api/follow-up/tasks?due_within_days=2")
        self.assertEqual(fu_res.status_code, 200)
        summary = fu_res.json()["data"]["summary"]
        self.assertEqual(summary["overdue_count"], 1)
        self.assertEqual(summary["due_soon_count"], 1)
        self.assertEqual(summary["missing_deadline_count"], 1)

        # 6. AI Chat Orchestrator tự route sang các skill chuyên dụng
        chat_fu = self.client.post("/api/ai/chat", json={"message": "Có task nào quá hạn không?"})
        self.assertEqual(chat_fu.status_code, 200)
        self.assertEqual(chat_fu.json()["data"]["routed_skill"], "follow_up")

        chat_rd = self.client.post(
            "/api/ai/chat",
            json={"message": "Case này đã sẵn sàng đóng chưa?", "case_id": case_id},
        )
        self.assertEqual(chat_rd.status_code, 200)
        self.assertEqual(chat_rd.json()["data"]["routed_skill"], "readiness_check")

        # 7. Router status endpoint
        st_res = self.client.get("/api/ai/router/status")
        self.assertEqual(st_res.status_code, 200)
        self.assertTrue(st_res.json()["data"]["paid_guard_active"])

    
    def test_06_approve_then_attention(self):
        url = "/api/follow-up/attention?as_of=2026-11-29&days_ahead=2"

        # Chưa approval -> chưa có Task
        assert self.client.get(url).json()["data"]["total"] == 0

        approved = self.client.post("/api/cases/approve", json={
            "actor": "Demo reviewer",
            "reviewed_case": {
                "title": "Máy đóng gói A rung",
                "description": "Cuộc họp ghi nhận máy A bị rung",
                "category": "EQUIPMENT_ISSUE",
                "priority": "HIGH"
            },
            "reviewed_tasks": [
                {
                    "title": "Kiểm tra máy A",
                    "assignee": "Lan",
                    "due_date": "2026-11-30"
                },
                {
                    "title": "Báo cáo kết quả",
                    "assignee": "Huy",
                    "due_date": None
                }
            ],
            "source_type": "MEETING",
            "source_content": "Cuộc họp ghi nhận máy A bị rung"
        })

        assert approved.status_code == 201

        result = self.client.get(url)
        assert result.status_code == 200

        data = result.json()["data"]
        assert data["total"] == 2
        assert data["summary"]["due_soon"] == 1
        assert data["summary"]["missing_due_date"] == 1



if __name__ == "__main__":
    unittest.main()