"""
Unit tests cho D6 Operational Memory (P1).

Chạy: python -m unittest backend.tests.test_operational_memory -v

Dùng SQLite in-memory, không đụng file backend/data/flowops.db.
"""

import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.models import Base
from backend.models.case import Case
from backend.models.resolution import Resolution
from backend.services.case_service import create_case
from backend.services.task_service import create_task
from backend.services.workflow_service import change_case_status
from backend.services.evidence_service import create_evidence
from backend.services.resolution_service import verify_and_resolve_case
from backend.services.operational_memory_service import find_similar_cases
from backend.services.errors import ServiceValidationError


def make_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


def create_fully_resolved_case(db, title, description, category, resolution_summary):
    """Helper tạo một Case đã RESOLVED có đầy đủ Task, Evidence và Resolution."""
    case = create_case(db, title=title, description=description, category=category)
    task = create_task(db, case_id=case.id, title="Task hoàn tất")
    change_case_status(db, case_id=case.id, target_status="IN_PROGRESS", actor="user")
    change_task_status = __import__("backend.services.workflow_service", fromlist=["change_task_status"]).change_task_status
    change_task_status(db, task_id=task.id, target_status="IN_PROGRESS", actor="user")
    change_task_status(db, task_id=task.id, target_status="DONE", actor="user")
    change_case_status(db, case_id=case.id, target_status="PENDING_VERIFICATION", actor="user")
    create_evidence(db, case_id=case.id, uploaded_by="lan", note="Minh chứng")
    verify_and_resolve_case(db, case_id=case.id, summary=resolution_summary, actor="huy")
    return case


class TestOperationalMemory(unittest.TestCase):
    """Tests cho find_similar_cases (P1)."""

    def setUp(self):
        self.db = make_session()
        # Tạo các Case ở các trạng thái khác nhau
        self.case_res1 = create_fully_resolved_case(
            self.db,
            title="Lỗi đóng gói bao bì rách màng",
            description="Khách hàng phản ánh lô hàng rách màng seal",
            category="QUALITY_ISSUE",
            resolution_summary="Đã thay màng seal và kiểm tra lại toàn bộ lô hàng",
        )
        self.case_res2 = create_fully_resolved_case(
            self.db,
            title="Sự cố máy dán nhãn",
            description="Máy dán nhãn bị lệch vị trí",
            category="EQUIPMENT",
            resolution_summary="Đã hiệu chỉnh lại cảm biến quang của máy dán nhãn",
        )
        # Case chưa resolved (OPEN) không nên được trả về
        self.case_open = create_case(
            self.db,
            title="Lỗi đóng gói khác",
            description="Đang xử lý",
            category="QUALITY_ISSUE",
        )

    def tearDown(self):
        self.db.close()

    def test_find_similar_cases_keyword_match(self):
        """Tìm case tương tự bằng từ khóa tiếng Việt thành công."""
        results = find_similar_cases(self.db, query="rách màng seal")
        self.assertGreaterEqual(len(results), 1)
        self.assertEqual(results[0]["case_id"], self.case_res1.id)
        self.assertIn("màng", results[0]["matched_terms"])

    def test_find_similar_cases_excludes_open(self):
        """Không trả về các Case OPEN hoặc chưa RESOLVED/CLOSED."""
        results = find_similar_cases(self.db, query="đóng gói")
        case_ids = [r["case_id"] for r in results]
        self.assertIn(self.case_res1.id, case_ids)
        self.assertNotIn(self.case_open.id, case_ids)

    def test_find_similar_cases_exclude_case_id(self):
        """exclude_case_id hoạt động đúng (không tự match chính nó)."""
        results = find_similar_cases(
            self.db,
            query="rách màng seal",
            exclude_case_id=self.case_res1.id,
        )
        case_ids = [r["case_id"] for r in results]
        self.assertNotIn(self.case_res1.id, case_ids)

    def test_find_similar_cases_no_match(self):
        """Không match từ khóa -> trả list rỗng []."""
        results = find_similar_cases(self.db, query="xyznonexistent123")
        self.assertEqual(results, [])

    def test_find_similar_cases_empty_query(self):
        """Query rỗng -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            find_similar_cases(self.db, query="   ")

    def test_find_similar_cases_limit_respected(self):
        """Giới hạn limit được tôn trọng."""
        results = find_similar_cases(self.db, query="máy dán đóng gói", limit=1)
        self.assertLessEqual(len(results), 1)


if __name__ == "__main__":
    unittest.main()