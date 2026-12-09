"""
Integration HTTP Tests for FlowOps AI API.

Chạy:
    python -m unittest backend.tests.test_api_integration -v

Sử dụng:
    fastapi.testclient.TestClient
    SQLite in-memory + StaticPool + PRAGMA foreign_keys=ON
    app.dependency_overrides[get_db]
Không ghi vào backend/data/flowops.db.
"""

import io
import shutil
import tempfile
import unittest
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.config import settings
from backend.db.database import get_db
from backend.main import app
from backend.models import Base, Case, Event, Evidence, Resolution, Source, Task

# In-memory test engine với StaticPool và FK
test_engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(test_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


class TestAPIIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.dependency_overrides[get_db] = override_get_db
        cls.client = TestClient(app)
        cls.test_upload_dir = Path("test_uploads")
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
        self.db = TestingSessionLocal()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=test_engine)
        if self.test_upload_dir.exists():
            for f in self.test_upload_dir.iterdir():
                if f.is_file():
                    try:
                        f.unlink()
                    except OSError:
                        pass

    # 1. Health check
    def test_01_health_check(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertTrue(data["success"])
        self.assertEqual(data["data"]["status"], "ok")

    # 2. Openapi routes
    def test_02_openapi_and_routes(self):
        res = self.client.get("/openapi.json")
        self.assertEqual(res.status_code, 200)
        schema = res.json()
        paths = schema.get("paths", {})
        self.assertIn("/health", paths)
        self.assertIn("/api/cases", paths)
        self.assertIn("/api/cases/approve", paths)
        self.assertIn("/api/cases/{case_id}/tasks/approve", paths)
        self.assertIn("/api/tasks", paths)
        self.assertIn("/api/tasks/{task_id}/status", paths)
        self.assertIn("/api/cases/{case_id}/evidence", paths)
        self.assertIn("/api/ai/extract-case", paths)

    def test_analytics_overview(self):
        res = self.client.get("/api/analytics/overview")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["data"]["cases"]["total"], 0)
        self.assertEqual(body["data"]["tasks"]["total"], 0)
        self.assertEqual(len(body["data"]["incident_trend"]), 6)

    def test_evidence_absolute_upload_root(self):
        original = settings.upload_dir
        with tempfile.TemporaryDirectory() as directory:
            settings.upload_dir = directory
            try:
                self.test_11_evidence_note_and_image()
                stored = self.db.execute(select(Evidence)).scalars().all()
                keys = [item.file_path for item in stored if item.file_path]
                self.assertEqual(len(keys), 1)
                self.assertEqual(Path(keys[0]).name, keys[0])
                self.assertTrue((Path(directory) / keys[0]).is_file())
            finally:
                settings.upload_dir = original

    # 3. Manual Case creation & listing
    def test_03_manual_case_create_and_list(self):
        payload = {
            "title": "Manual Case Title",
            "description": "Manual Description",
            "category": "PACKAGING_DEFECT",
            "priority": "HIGH",
            "source": {
                "source_type": "COMPLAINT",
                "raw_text": "Manual complaint source text",
            },
        }
        res = self.client.post("/api/cases", json=payload)
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertTrue(body["success"])
        case_id = body["data"]["case_id"]
        self.assertTrue(case_id.startswith("CASE-"))

        # List cases
        list_res = self.client.get("/api/cases?priority=HIGH")
        self.assertEqual(list_res.status_code, 200)
        list_body = list_res.json()
        self.assertTrue(list_body["success"])
        self.assertGreaterEqual(list_body["data"]["total"], 1)

    # 4. Atomic Approval Route
    def test_04_approve_case_atomic(self):
        # Database must be empty before call
        self.assertEqual(self.db.execute(select(Case)).scalars().all(), [])

        payload = {
            "actor": "Quản lý xưởng",
            "reviewed_case": {
                "title": "Lỗi đóng gói lô PKG-104",
                "description": "Khách phản ánh 10 sản phẩm lỗi",
                "category": "PACKAGING_DEFECT",
                "priority": "HIGH",
            },
            "reviewed_tasks": [
                {
                    "title": "Kiểm tra máy đóng gói A",
                    "description": "Kiểm tra thanh nhiệt",
                    "assignee": "Lan",
                    "due_date": "2026-11-27",
                }
            ],
            "source_type": "COMPLAINT",
            "source_content": "Lô PKG-104 có 10 sản phẩm bị lỗi đóng gói.",
        }
        res = self.client.post("/api/cases/approve", json=payload)
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertTrue(body["success"])
        case_data = body["data"]["case"]
        tasks_data = body["data"]["tasks"]
        source_id = body["data"]["source_id"]

        self.assertTrue(case_data["case_id"].startswith("CASE-"))
        self.assertEqual(case_data["status"], "OPEN")
        self.assertEqual(len(tasks_data), 1)
        self.assertEqual(tasks_data[0]["status"], "TODO")
        self.assertEqual(tasks_data[0]["due_date"], "2026-11-27")
        self.assertTrue(source_id.startswith("SRC-"))

        # Verify DB records
        case_in_db = self.db.get(Case, case_data["case_id"])
        self.assertIsNotNone(case_in_db)
        self.assertEqual(case_in_db.title, "Lỗi đóng gói lô PKG-104")

        task_in_db = self.db.get(Task, tasks_data[0]["task_id"])
        self.assertIsNotNone(task_in_db)
        self.assertEqual(task_in_db.due_date, date(2026, 11, 27))

        # Check events
        events = self.db.execute(
            select(Event).where(Event.case_id == case_in_db.id)
        ).scalars().all()
        actions = [e.action for e in events]
        self.assertIn("CASE_CREATED", actions)
        self.assertIn("SOURCE_ATTACHED", actions)
        self.assertIn("TASK_CREATED", actions)

    # 5. Approval validation (missing actor, null due_date)
    def test_05_approval_validation(self):
        # Missing actor -> 422
        bad_payload = {
            "reviewed_case": {
                "title": "T",
                "description": "D",
            },
            "reviewed_tasks": [],
            "source_content": "C",
        }
        res = self.client.post("/api/cases/approve", json=bad_payload)
        self.assertEqual(res.status_code, 422)
        err = res.json()
        self.assertFalse(err["success"])
        self.assertEqual(err["error"]["code"], "VALIDATION_ERROR")

        # Due date null accepted
        valid_payload = {
            "actor": "Admin",
            "reviewed_case": {
                "title": "Case with Null Date",
                "description": "Desc",
            },
            "reviewed_tasks": [
                {"title": "Task without due date", "assignee": "Nam", "due_date": None}
            ],
            "source_type": "CHAT",
            "source_content": "Chat content",
        }
        res2 = self.client.post("/api/cases/approve", json=valid_payload)
        self.assertEqual(res2.status_code, 201)
        self.assertIsNone(res2.json()["data"]["tasks"][0]["due_date"])

    # 6. Approval rollback on invalid task title
    def test_06_approval_rollback_on_error(self):
        initial_cases = len(self.db.execute(select(Case)).scalars().all())
        payload = {
            "actor": "Manager",
            "reviewed_case": {
                "title": "Rollback Test Case",
                "description": "Description",
            },
            "reviewed_tasks": [
                {"title": "", "due_date": None}  # empty title -> invalid
            ],
            "source_type": "COMPLAINT",
            "source_content": "Some content",
        }
        res = self.client.post("/api/cases/approve", json=payload)
        self.assertIn(res.status_code, [400, 422])

        # Verify nothing was committed
        final_cases = len(self.db.execute(select(Case)).scalars().all())
        self.assertEqual(initial_cases, final_cases)

    # 7. Approve tasks to existing Case
    def test_07_approve_tasks_existing_case(self):
        # Create case first
        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Existing Case", "description": "D"},
                "reviewed_tasks": [],
                "source_type": "COMPLAINT",
                "source_content": "Original complaint",
            },
        )
        case_id = appr_res.json()["data"]["case"]["case_id"]

        # Approve additional tasks
        res = self.client.post(
            f"/api/cases/{case_id}/tasks/approve",
            json={
                "actor": "Leader",
                "source_type": "MEETING",
                "source_content": "Meeting minutes: Lan inspect machine A",
                "reviewed_tasks": [
                    {"title": "Task from Meeting", "assignee": "Lan", "due_date": None}
                ],
            },
        )
        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertTrue(body["success"])
        self.assertEqual(len(body["data"]["tasks"]), 1)
        self.assertEqual(body["data"]["tasks"][0]["title"], "Task from Meeting")

    # 8. Task Status Transition (TODO -> IN_PROGRESS -> DONE)
    def test_08_task_status_transition(self):
        # Create case and task
        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Task Flow Case", "description": "D"},
                "reviewed_tasks": [{"title": "Step 1", "assignee": "Lan"}],
                "source_type": "COMPLAINT",
                "source_content": "Original complaint",
            },
        )
        task_id = appr_res.json()["data"]["tasks"][0]["task_id"]

        # 1. Invalid jump: TODO -> DONE should be rejected (400)
        res_bad = self.client.patch(
            f"/api/tasks/{task_id}/status",
            json={"status": "DONE", "actor": "Lan"},
        )
        self.assertEqual(res_bad.status_code, 400)
        self.assertEqual(res_bad.json()["error"]["code"], "INVALID_STATE_TRANSITION")

        # 2. Valid: TODO -> IN_PROGRESS
        res_step1 = self.client.patch(
            f"/api/tasks/{task_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Lan"},
        )
        self.assertEqual(res_step1.status_code, 200)
        self.assertEqual(res_step1.json()["data"]["status"], "IN_PROGRESS")

        # 3. Valid: IN_PROGRESS -> DONE
        res_step2 = self.client.patch(
            f"/api/tasks/{task_id}/status",
            json={"status": "DONE", "actor": "Lan"},
        )
        self.assertEqual(res_step2.status_code, 200)
        self.assertEqual(res_step2.json()["data"]["status"], "DONE")

    # 9. Case Status Transition
    def test_09_case_status_transition(self):
        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Case Flow", "description": "D"},
                "reviewed_tasks": [{"title": "T1", "assignee": "Lan"}],
                "source_type": "COMPLAINT",
                "source_content": "Complaint",
            },
        )
        case_id = appr_res.json()["data"]["case"]["case_id"]

        # Invalid jump: OPEN -> RESOLVED
        bad_res = self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "RESOLVED", "actor": "Leader"},
        )
        self.assertEqual(bad_res.status_code, 400)

        # Valid: OPEN -> IN_PROGRESS
        ok_res = self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Leader"},
        )
        self.assertEqual(ok_res.status_code, 200)
        self.assertEqual(ok_res.json()["data"]["status"], "IN_PROGRESS")

    # 10. Case Detail Serialization
    def test_10_case_detail_serialization(self):
        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Detail Test", "description": "D"},
                "reviewed_tasks": [{"title": "T1", "due_date": "2026-11-28"}],
                "source_type": "COMPLAINT",
                "source_content": "Complaint",
            },
        )
        case_id = appr_res.json()["data"]["case"]["case_id"]

        res = self.client.get(f"/api/cases/{case_id}")
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertEqual(data["case_id"], case_id)
        self.assertIn("tasks", data)
        self.assertIn("sources", data)
        self.assertIn("evidences", data)
        self.assertIn("events", data)
        self.assertEqual(data["tasks"][0]["due_date"], "2026-11-28")

    # 11. Evidence Upload & Note
    def test_11_evidence_note_and_image(self):
        # Setup case in IN_PROGRESS
        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Evidence Case", "description": "D"},
                "reviewed_tasks": [{"title": "T1", "assignee": "Lan"}],
                "source_type": "COMPLAINT",
                "source_content": "Complaint",
            },
        )
        case_id = appr_res.json()["data"]["case"]["case_id"]
        task_id = appr_res.json()["data"]["tasks"][0]["task_id"]

        self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Leader"},
        )

        # A. Note only evidence
        note_res = self.client.post(
            f"/api/cases/{case_id}/evidence",
            data={
                "uploaded_by": "Lan",
                "task_id": task_id,
                "note": "Field note: checked machine A",
            },
        )
        self.assertEqual(note_res.status_code, 201)
        note_data = note_res.json()["data"]
        self.assertIsNone(note_data["file_url"])
        self.assertEqual(note_data["note"], "Field note: checked machine A")

        # B. Image upload evidence (Valid JPEG bytes: \xff\xd8\xff\xe0...)
        jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00`\x00`\x00\x00\xff\xdb"
        file_obj = io.BytesIO(jpeg_bytes)
        img_res = self.client.post(
            f"/api/cases/{case_id}/evidence",
            data={
                "uploaded_by": "Lan",
                "task_id": task_id,
                "note": "Photo of machine A",
            },
            files={"file": ("photo.jpg", file_obj, "image/jpeg")},
        )
        self.assertEqual(img_res.status_code, 201)
        img_data = img_res.json()["data"]
        self.assertIsNotNone(img_data["file_url"])
        self.assertTrue(img_data["file_url"].startswith("/api/evidence/file/"))

        # Access file
        file_url = img_data["file_url"]
        get_file_res = self.client.get(file_url)
        self.assertEqual(get_file_res.status_code, 200)
        self.assertEqual(get_file_res.content, jpeg_bytes)

    # 12. Evidence with task from different case rejected
    def test_12_evidence_wrong_case_task(self):
        # Case 1
        res1 = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "C1", "description": "D"},
                "reviewed_tasks": [{"title": "T1"}],
                "source_type": "COMPLAINT",
                "source_content": "Complaint",
            },
        )
        case1_id = res1.json()["data"]["case"]["case_id"]

        # Case 2
        res2 = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "C2", "description": "D"},
                "reviewed_tasks": [{"title": "T2"}],
                "source_type": "COMPLAINT",
                "source_content": "Complaint",
            },
        )
        case2_id = res2.json()["data"]["case"]["case_id"]
        task2_id = res2.json()["data"]["tasks"][0]["task_id"]

        self.client.patch(
            f"/api/cases/{case1_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Leader"},
        )

        # Upload to case 1 with task 2
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        res = self.client.post(
            f"/api/cases/{case1_id}/evidence",
            data={"uploaded_by": "Lan", "task_id": task2_id},
            files={"file": ("test.png", io.BytesIO(png_bytes), "image/png")},
        )
        self.assertEqual(res.status_code, 400)

        # Verify no file was left in test_upload_dir
        leftover = list(self.test_upload_dir.glob(f"{case1_id}_*"))
        self.assertEqual(len(leftover), 0)

    # 13. Invalid image format rejected
    def test_13_invalid_file_rejected(self):
        res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "C", "description": "D"},
                "reviewed_tasks": [{"title": "T"}],
                "source_type": "COMPLAINT",
                "source_content": "Complaint",
            },
        )
        case_id = res.json()["data"]["case"]["case_id"]
        self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Leader"},
        )

        # Fake jpg containing text
        bad_file = io.BytesIO(b"Not an image content")
        bad_res = self.client.post(
            f"/api/cases/{case_id}/evidence",
            data={"uploaded_by": "Lan"},
            files={"file": ("fake.jpg", bad_file, "image/jpeg")},
        )
        self.assertEqual(bad_res.status_code, 400)

    # 14. Resolution verification and default close_case=False
    def test_14_resolution_and_close_case_default(self):
        # Create case, task, progress to PENDING_VERIFICATION with evidence
        res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Resolution Flow", "description": "D"},
                "reviewed_tasks": [{"title": "Fix Packaging"}],
                "source_type": "COMPLAINT",
                "source_content": "Complaint",
            },
        )
        case_id = res.json()["data"]["case"]["case_id"]
        task_id = res.json()["data"]["tasks"][0]["task_id"]

        # Move case to IN_PROGRESS
        self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Leader"},
        )

        # Add evidence
        self.client.post(
            f"/api/cases/{case_id}/evidence",
            data={"uploaded_by": "Lan", "note": "Fixed machine A"},
        )

        # Try to resolve while task is not DONE -> should fail (409 ConflictError or 400)
        resolve_fail = self.client.post(
            f"/api/cases/{case_id}/resolve",
            json={
                "verified_by": "Leader",
                "resolution_summary": "All done",
            },
        )
        self.assertIn(resolve_fail.status_code, [400, 409])
        self.assertIn(resolve_fail.json()["error"]["code"], ["VALIDATION_ERROR", "CONFLICT"])

        # Mark task IN_PROGRESS -> DONE
        self.client.patch(
            f"/api/tasks/{task_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Lan"},
        )
        self.client.patch(
            f"/api/tasks/{task_id}/status",
            json={"status": "DONE", "actor": "Lan"},
        )

        # Move case to PENDING_VERIFICATION
        self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "PENDING_VERIFICATION", "actor": "Leader"},
        )

        # Now resolve: close_case defaults to False!
        resolve_ok = self.client.post(
            f"/api/cases/{case_id}/resolve",
            json={
                "verified_by": "Leader",
                "resolution_summary": "Issue fixed completely",
                "approved_customer_reply": "Dear customer, issue resolved.",
            },
        )
        self.assertEqual(resolve_ok.status_code, 200)
        # Case should be RESOLVED, not automatically CLOSED
        self.assertEqual(resolve_ok.json()["data"]["status"], "RESOLVED")

    # 15. Closing Case requires confirmation
    def test_15_closing_case_requires_confirmation(self):
        # Take the resolved case and test closing
        # Create and advance a case to RESOLVED
        res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Close Flow", "description": "D"},
                "reviewed_tasks": [{"title": "T"}],
                "source_type": "COMPLAINT",
                "source_content": "C",
            },
        )
        case_id = res.json()["data"]["case"]["case_id"]
        task_id = res.json()["data"]["tasks"][0]["task_id"]

        self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Leader"},
        )
        self.client.post(
            f"/api/cases/{case_id}/evidence",
            data={"uploaded_by": "Lan", "note": "Evidence note"},
        )
        self.client.patch(
            f"/api/tasks/{task_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Lan"},
        )
        self.client.patch(
            f"/api/tasks/{task_id}/status",
            json={"status": "DONE", "actor": "Lan"},
        )
        self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "PENDING_VERIFICATION", "actor": "Leader"},
        )
        self.client.post(
            f"/api/cases/{case_id}/resolve",
            json={"verified_by": "Leader", "resolution_summary": "Done"},
        )

        # Attempt to close without closure_confirmed -> 400
        close_fail = self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "CLOSED", "actor": "Leader", "closure_confirmed": False},
        )
        self.assertEqual(close_fail.status_code, 400)

        # Close with closure_confirmed=True -> 200
        close_ok = self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "CLOSED", "actor": "Leader", "closure_confirmed": True},
        )
        self.assertEqual(close_ok.status_code, 200)
        self.assertEqual(close_ok.json()["data"]["status"], "CLOSED")

    # 16. Error payloads standardization
    def test_16_error_payload_standardization(self):
        # 404
        r404 = self.client.get("/api/cases/CASE-nonexistent")
        self.assertEqual(r404.status_code, 404)
        e404 = r404.json()
        self.assertFalse(e404["success"])
        self.assertEqual(e404["error"]["code"], "NOT_FOUND")

        # 422
        r422 = self.client.post("/api/cases", json={})
        self.assertEqual(r422.status_code, 422)
        e422 = r422.json()
        self.assertFalse(e422["success"])
        self.assertEqual(e422["error"]["code"], "VALIDATION_ERROR")
        self.assertIsInstance(e422["error"]["details"], list)

    # 17. AI proposal does NOT write to database
    def test_17_ai_proposal_does_not_touch_db(self):
        cases_before = len(self.db.execute(select(Case)).scalars().all())
        tasks_before = len(self.db.execute(select(Task)).scalars().all())

        res = self.client.post(
            "/api/ai/extract-case",
            json={
                "source_type": "complaint",
                "raw_text": "Khách hàng phản ánh lô PKG-104 có 10 sản phẩm bị lỗi đóng gói.",
            },
        )
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["success"])
        self.assertIn("proposed_case", body["data"])
        self.assertIn("proposed_tasks", body["data"])
        self.assertEqual(body["meta"]["mode"], "mock")

        cases_after = len(self.db.execute(select(Case)).scalars().all())
        tasks_after = len(self.db.execute(select(Task)).scalars().all())
        self.assertEqual(cases_before, cases_after)
        self.assertEqual(tasks_before, tasks_after)

        # Check extract-tasks
        res_tasks = self.client.post(
            "/api/ai/extract-tasks",
            json={
                "case_id": "CASE-104",
                "source_type": "meeting_transcript",
                "raw_text": "Lan kiểm tra máy đóng gói A và báo cáo trước 17h.",
            },
        )
        self.assertEqual(res_tasks.status_code, 200)
        self.assertEqual(res_tasks.json()["data"]["case_id"], "CASE-104")

        # Check draft-reply
        res_reply = self.client.post(
            "/api/ai/draft-reply",
            json={"case_id": "CASE-104"},
        )
        self.assertEqual(res_reply.status_code, 200)
        self.assertIn("draft_customer_reply", res_reply.json()["data"])
    # 18. AI P1 endpoints (similar-cases, match-task, analyze-field) & no DB write
    def test_18_ai_p1_endpoints_and_no_db_write(self):
        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Lỗi máy đóng gói A", "description": "Rách thùng"},
                "reviewed_tasks": [{"title": "Kiểm tra thanh nhiệt máy A", "assignee": "Lan"}],
                "source_type": "COMPLAINT",
                "source_content": "Lô hàng bị rách 5 thùng carton.",
            },
        )
        case_id = appr_res.json()["data"]["case"]["case_id"]
        task_id = appr_res.json()["data"]["tasks"][0]["task_id"]

        cases_before = len(self.db.execute(select(Case)).scalars().all())
        tasks_before = len(self.db.execute(select(Task)).scalars().all())

        # similar-cases (mock mode)
        res_sim = self.client.post(
            "/api/ai/similar-cases",
            json={"query_text": "Thùng carton bị rách ở máy đóng gói"},
        )
        self.assertEqual(res_sim.status_code, 200)
        self.assertTrue(res_sim.json()["success"])
        self.assertIsInstance(res_sim.json()["data"]["similar_cases"], list)

        # match-task với case_id không tồn tại -> 404 NOT_FOUND
        res_match_404 = self.client.post(
            "/api/ai/match-task",
            json={"case_id": "CASE-NONEXISTENT", "update_text": "Đã kiểm tra xong máy A"},
        )
        self.assertEqual(res_match_404.status_code, 404)
        self.assertEqual(res_match_404.json()["error"]["code"], "NOT_FOUND")

        # match-task với case_id hợp lệ -> 200
        res_match_ok = self.client.post(
            "/api/ai/match-task",
            json={"case_id": case_id, "update_text": "Lan đã kiểm tra thanh nhiệt máy A xong"},
        )
        self.assertEqual(res_match_ok.status_code, 200)
        self.assertTrue(res_match_ok.json()["success"])

        # analyze-field -> 200
        res_field = self.client.post(
            "/api/ai/analyze-field",
            json={
                "case_id": case_id,
                "task_id": task_id,
                "note": "Đã thay cảm biến nhiệt và chạy thử 20 phút",
                "has_image_evidence": True,
            },
        )
        self.assertEqual(res_field.status_code, 200)
        self.assertTrue(res_field.json()["success"])

        # Xác nhận AI không tự ghi DB
        self.assertEqual(cases_before, len(self.db.execute(select(Case)).scalars().all()))
        self.assertEqual(tasks_before, len(self.db.execute(select(Task)).scalars().all()))

    # 19. LLM failure handling (timeout, bad JSON, connection error -> graceful fallback)
    def test_19_ai_llm_failure_graceful_fallback(self):
        from unittest.mock import patch

        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Fallback Case", "description": "Desc"},
                "reviewed_tasks": [{"title": "Inspect line A", "assignee": "Lan"}],
                "source_type": "COMPLAINT",
                "source_content": "Raw complaint",
            },
        )
        case_id = appr_res.json()["data"]["case"]["case_id"]
        task_id = appr_res.json()["data"]["tasks"][0]["task_id"]

        with (
            patch("backend.api.ai._real_ai_enabled", return_value=True),
            patch("backend.api.ai._engine") as mock_engine_factory,
        ):
            eng = mock_engine_factory.return_value

            # Timeout trên extract-case
            eng.propose_case_for_backend.side_effect = TimeoutError("Gemini request timed out")
            r1 = self.client.post(
                "/api/ai/extract-case",
                json={"source_type": "complaint", "raw_text": "Lô PKG-200 bị lỗi đóng gói 5 thùng."},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.json()["meta"]["mode"], "fallback")
            self.assertIn("timeout", r1.json()["warnings"][0].lower())

            # JSON/schema lỗi trên extract-tasks
            eng.propose_tasks_for_backend.side_effect = ValueError("Invalid JSON from LLM")
            r2 = self.client.post(
                "/api/ai/extract-tasks",
                json={
                    "case_id": case_id,
                    "source_type": "meeting_transcript",
                    "raw_text": "Lan kiểm tra máy đóng gói A trước 17h.",
                },
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["meta"]["mode"], "fallback")
            self.assertIn("định dạng", r2.json()["warnings"][0].lower())

            # Lỗi kết nối trên draft-reply
            eng.propose_draft_reply_for_backend.side_effect = ConnectionError("Network unreachable")
            r3 = self.client.post("/api/ai/draft-reply", json={"case_id": case_id})
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.json()["meta"]["mode"], "fallback")
            self.assertIn("kết nối", r3.json()["warnings"][0].lower())

            # Lỗi kết nối trên similar-cases
            eng.propose_similar_cases_for_backend.side_effect = RuntimeError("Upstream 503")
            r4 = self.client.post(
                "/api/ai/similar-cases",
                json={"query_text": "Máy đóng gói bị kẹt băng chuyền"},
            )
            self.assertEqual(r4.status_code, 200)
            self.assertEqual(r4.json()["meta"]["mode"], "fallback")
            self.assertEqual(r4.json()["data"]["similar_cases"], [])

            # Timeout trên match-task
            eng.match_existing_task.side_effect = TimeoutError("Timeout")
            r5 = self.client.post(
                "/api/ai/match-task",
                json={"case_id": case_id, "update_text": "Đã kiểm tra xong dây chuyền A"},
            )
            self.assertEqual(r5.status_code, 200)
            self.assertEqual(r5.json()["meta"]["mode"], "fallback")
            self.assertEqual(r5.json()["data"]["action"], "CREATE")

            # Lỗi định dạng trên analyze-field
            eng.analyze_field_update.side_effect = ValueError("Bad JSON")
            r6 = self.client.post(
                "/api/ai/analyze-field",
                json={
                    "case_id": case_id,
                    "task_id": task_id,
                    "note": "Đã siết lại ốc đầu hàn nhiệt",
                    "has_image_evidence": False,
                },
            )
            self.assertEqual(r6.status_code, 200)
            self.assertEqual(r6.json()["meta"]["mode"], "fallback")
            self.assertTrue(r6.json()["data"]["needs_more_evidence"])

    # 20. Tasks pagination total count uses SQL COUNT
    def test_20_tasks_pagination_total_count(self):
        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Pagination Case", "description": "D"},
                "reviewed_tasks": [
                    {"title": "Task 1", "assignee": "Lan"},
                    {"title": "Task 2", "assignee": "Lan"},
                    {"title": "Task 3", "assignee": "Huy"},
                ],
                "source_type": "COMPLAINT",
                "source_content": "Complaint",
            },
        )
        case_id = appr_res.json()["data"]["case"]["case_id"]

        res = self.client.get(f"/api/tasks?case_id={case_id}&limit=2&offset=0")
        self.assertEqual(res.status_code, 200)
        data = res.json()["data"]
        self.assertEqual(len(data["items"]), 2)
        self.assertEqual(data["total"], 3)

    # 21. Path traversal blocked on evidence file download
    def test_21_evidence_path_traversal_blocked(self):
        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Leader",
                "reviewed_case": {"title": "Security Case", "description": "D"},
                "reviewed_tasks": [{"title": "T1"}],
                "source_type": "COMPLAINT",
                "source_content": "Complaint",
            },
        )
        case_id = appr_res.json()["data"]["case"]["case_id"]
        self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Leader"},
        )

        jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00`\x00`\x00\x00\xff\xdb"
        up_res = self.client.post(
            f"/api/cases/{case_id}/evidence",
            data={"uploaded_by": "Lan", "note": "Valid upload"},
            files={"file": ("ok.jpg", io.BytesIO(jpeg_bytes), "image/jpeg")},
        )
        self.assertEqual(up_res.status_code, 201)
        evidence_id = up_res.json()["data"]["evidence_id"]

        # Giả lập đường dẫn bị sửa leo ra ngoài thư mục uploads
        ev = self.db.get(Evidence, evidence_id)
        ev.file_path = "../../.env"
        self.db.commit()

        bad_get = self.client.get(f"/api/evidence/file/{evidence_id}")
        self.assertEqual(bad_get.status_code, 400)
        self.assertEqual(bad_get.json()["error"]["code"], "VALIDATION_ERROR")

    # 22. D5 Field Update end-to-end flow (analyze -> upload -> case detail -> download)
    def test_22_field_update_end_to_end(self):
        appr_res = self.client.post(
            "/api/cases/approve",
            json={
                "actor": "Quản lý xưởng",
                "reviewed_case": {"title": "Lỗi băng chuyền B", "description": "Chạy lệch nhịp"},
                "reviewed_tasks": [{"title": "Căn chỉnh băng chuyền B", "assignee": "Huy"}],
                "source_type": "COMPLAINT",
                "source_content": "Băng chuyền B lệch nhịp làm móp thùng.",
            },
        )
        case_id = appr_res.json()["data"]["case"]["case_id"]
        task_id = appr_res.json()["data"]["tasks"][0]["task_id"]

        self.client.patch(
            f"/api/cases/{case_id}/status",
            json={"status": "IN_PROGRESS", "actor": "Quản lý xưởng"},
        )

        # 1. Kỹ thuật viên kiểm tra ghi chú hiện trường trước khi gửi
        analyze_res = self.client.post(
            "/api/ai/analyze-field",
            json={
                "case_id": case_id,
                "task_id": task_id,
                "note": "Đã căn chỉnh trục kéo băng chuyền B và chạy thử ổn định.",
                "has_image_evidence": True,
            },
        )
        self.assertEqual(analyze_res.status_code, 200)
        self.assertTrue(analyze_res.json()["success"])

        # 2. Gửi ghi chú hiện trường kèm ảnh PNG hợp lệ
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        upload_res = self.client.post(
            f"/api/cases/{case_id}/evidence",
            data={
                "uploaded_by": "Huy",
                "task_id": task_id,
                "note": "Đã căn chỉnh trục kéo băng chuyền B và chạy thử ổn định.",
            },
            files={"file": ("field_b.png", io.BytesIO(png_bytes), "image/png")},
        )
        self.assertEqual(upload_res.status_code, 201)
        evi_data = upload_res.json()["data"]
        self.assertEqual(evi_data["task_id"], task_id)
        self.assertTrue(evi_data["file_url"].startswith("/api/evidence/file/"))

        # 3. Kiểm tra danh sách evidence & chi tiết Case đồng bộ
        list_res = self.client.get(f"/api/cases/{case_id}/evidence?task_id={task_id}")
        self.assertEqual(list_res.status_code, 200)
        self.assertEqual(list_res.json()["data"]["total"], 1)

        detail_res = self.client.get(f"/api/cases/{case_id}")
        self.assertEqual(detail_res.status_code, 200)
        self.assertEqual(len(detail_res.json()["data"]["evidences"]), 1)

        # 4. Tải lại ảnh minh chứng
        dl_res = self.client.get(evi_data["file_url"])
        self.assertEqual(dl_res.status_code, 200)
        self.assertEqual(dl_res.content, png_bytes)
    # 23. Cases SQL filter by priority + pagination total count
    def test_23_cases_sql_filter_and_pagination_total(self):
        for i in range(3):
            self.client.post(
                "/api/cases",
                json={
                    "title": f"Low Case {i}",
                    "description": "Low priority description",
                    "priority": "LOW",
                },
            )
        for i in range(2):
            self.client.post(
                "/api/cases",
                json={
                    "title": f"High Case {i}",
                    "description": "High priority description",
                    "priority": "HIGH",
                },
            )

        # Lọc HIGH với limit=1: phải trả 1 item nhưng total vẫn là 2
        res_high = self.client.get("/api/cases?priority=HIGH&limit=1&offset=0")
        self.assertEqual(res_high.status_code, 200)
        high_data = res_high.json()["data"]
        self.assertEqual(len(high_data["items"]), 1)
        self.assertEqual(high_data["total"], 2)
        self.assertEqual(high_data["items"][0]["priority"], "HIGH")

        # Lọc toàn bộ với limit=2: phải trả 2 items nhưng total là 5
        res_all = self.client.get("/api/cases?limit=2&offset=0")
        self.assertEqual(res_all.status_code, 200)
        self.assertEqual(len(res_all.json()["data"]["items"]), 2)
        self.assertEqual(res_all.json()["data"]["total"], 5)
if __name__ == "__main__":
    unittest.main()
