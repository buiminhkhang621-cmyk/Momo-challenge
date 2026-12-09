"""
Unit tests cho D5 Evidence Storage & Field Update.

Chạy: python -m unittest backend.tests.test_evidence -v

Dùng SQLite in-memory, không đụng file backend/data/flowops.db.
"""

import unittest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.models import Base
from backend.models.case import Case
from backend.models.task import Task
from backend.models.event import Event
from backend.services.case_service import create_case
from backend.services.task_service import create_task
from backend.services.workflow_service import change_case_status
from backend.services.evidence_service import (
    create_evidence,
    get_evidence,
    list_case_evidence,
    record_field_update,
)
from backend.services.errors import NotFoundError, ServiceValidationError


def make_session():
    """Tạo in-memory SQLite session với FK enforcement."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


def make_case_and_task(db, status="IN_PROGRESS"):
    """Tạo Case có status mong muốn và Task thuộc Case đó."""
    case = create_case(db, title="Case evidence", description="mô tả")
    task = create_task(db, case_id=case.id, title="Task evidence")
    if status != "OPEN":
        change_case_status(db, case_id=case.id, target_status=status, actor="demo_user")
    return case, task


class TestCreateEvidence(unittest.TestCase):
    """Tests cho create_evidence."""

    def setUp(self):
        self.db = make_session()

    def tearDown(self):
        self.db.close()

    def test_create_evidence_note_only(self):
        """Case IN_PROGRESS + note-only -> Evidence created, file_path=None."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        ev = create_evidence(
            self.db,
            case_id=case.id,
            uploaded_by="technician_lan",
            note="Đã thay màng và chạy thử 20 sản phẩm",
        )
        self.assertIsNotNone(ev.id)
        self.assertTrue(ev.id.startswith("EVD-"))
        self.assertEqual(ev.case_id, case.id)
        self.assertIsNone(ev.task_id)
        self.assertIsNone(ev.file_path)
        self.assertEqual(ev.note, "Đã thay màng và chạy thử 20 sản phẩm")
        self.assertEqual(ev.uploaded_by, "technician_lan")

    def test_create_evidence_file_only(self):
        """Case IN_PROGRESS + file_path-only -> Evidence created, note=None."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        ev = create_evidence(
            self.db,
            case_id=case.id,
            uploaded_by="technician_lan",
            file_path="evidence/CASE-104/demo.jpg",
        )
        self.assertIsNotNone(ev.id)
        self.assertEqual(ev.file_path, "evidence/CASE-104/demo.jpg")
        self.assertIsNone(ev.note)

    def test_create_evidence_file_and_note(self):
        """Case IN_PROGRESS + cả hai -> lưu đúng cả hai field."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        ev = create_evidence(
            self.db,
            case_id=case.id,
            uploaded_by="technician_lan",
            file_path="evidence/CASE-104/demo.jpg",
            note="Đã thay màng",
        )
        self.assertEqual(ev.file_path, "evidence/CASE-104/demo.jpg")
        self.assertEqual(ev.note, "Đã thay màng")

    def test_create_evidence_with_task(self):
        """Evidence gắn Task thuộc đúng Case."""
        case, task = make_case_and_task(self.db, "IN_PROGRESS")
        ev = create_evidence(
            self.db,
            case_id=case.id,
            task_id=task.id,
            uploaded_by="technician_lan",
            note="Kiểm tra máy A",
        )
        self.assertEqual(ev.task_id, task.id)

    def test_create_evidence_case_not_found(self):
        """Case không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            create_evidence(
                self.db, case_id="CASE-NONEXISTENT",
                uploaded_by="lan", note="nội dung",
            )

    def test_create_evidence_case_open(self):
        """Case OPEN -> từ chối (chỉ IN_PROGRESS/PENDING_VERIFICATION)."""
        case, _ = make_case_and_task(self.db, "OPEN")
        with self.assertRaises(ServiceValidationError):
            create_evidence(
                self.db, case_id=case.id, uploaded_by="lan", note="nội dung",
            )

    def test_create_evidence_case_closed(self):
        """Case CLOSED -> từ chối."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        case.status = "CLOSED"
        self.db.add(case)
        self.db.flush()
        with self.assertRaises(ServiceValidationError):
            create_evidence(
                self.db, case_id=case.id, uploaded_by="lan", note="nội dung",
            )

    def test_create_evidence_task_not_found(self):
        """Task không tồn tại -> NotFoundError."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        with self.assertRaises(NotFoundError):
            create_evidence(
                self.db, case_id=case.id, task_id="TASK-NONEXISTENT",
                uploaded_by="lan", note="nội dung",
            )

    def test_create_evidence_task_wrong_case(self):
        """Task thuộc Case khác -> ServiceValidationError."""
        case_a, _ = make_case_and_task(self.db, "IN_PROGRESS")
        case_b, _ = make_case_and_task(self.db, "IN_PROGRESS")
        task_b = create_task(self.db, case_id=case_b.id, title="Task B")
        with self.assertRaises(ServiceValidationError):
            create_evidence(
                self.db, case_id=case_a.id, task_id=task_b.id,
                uploaded_by="lan", note="nội dung",
            )

    def test_create_evidence_empty_content(self):
        """file_path=None và note=None -> ServiceValidationError."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        with self.assertRaises(ServiceValidationError):
            create_evidence(
                self.db, case_id=case.id, uploaded_by="lan",
                file_path=None, note=None,
            )

    def test_create_evidence_blank_content(self):
        """file_path='' và note='   ' -> ServiceValidationError."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        with self.assertRaises(ServiceValidationError):
            create_evidence(
                self.db, case_id=case.id, uploaded_by="lan",
                file_path="", note="   ",
            )

    def test_create_evidence_blank_uploaded_by(self):
        """uploaded_by blank -> ServiceValidationError."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        with self.assertRaises(ServiceValidationError):
            create_evidence(
                self.db, case_id=case.id, uploaded_by="   ",
                note="nội dung",
            )

    def test_create_evidence_file_path_absolute(self):
        """file_path tuyệt đối -> ServiceValidationError."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        with self.assertRaises(ServiceValidationError):
            create_evidence(
                self.db, case_id=case.id, uploaded_by="lan",
                file_path="/etc/passwd", note="nội dung",
            )

    def test_create_evidence_file_path_traversal(self):
        """file_path chứa '..' -> ServiceValidationError."""
        case, _ = make_case_and_task(self.db, "IN_PROGRESS")
        with self.assertRaises(ServiceValidationError):
            create_evidence(
                self.db, case_id=case.id, uploaded_by="lan",
                file_path="../evidence/foo.jpg", note="nội dung",
            )

class TestGetListEvidence(unittest.TestCase):
    """Tests cho get_evidence và list_case_evidence."""

    def setUp(self):
        self.db = make_session()
        self.case, self.task = make_case_and_task(self.db, "IN_PROGRESS")
        self.ev1 = create_evidence(
            self.db, case_id=self.case.id, task_id=self.task.id,
            uploaded_by="lan", file_path="evidence/CASE-104/a.jpg", note="Ảnh 1",
        )
        self.ev2 = create_evidence(
            self.db, case_id=self.case.id, uploaded_by="lan", note="Ghi chú 2",
        )

    def tearDown(self):
        self.db.close()

    def test_get_evidence_valid(self):
        """Lấy Evidence theo ID thành công."""
        ev = get_evidence(self.db, self.ev1.id)
        self.assertIsNotNone(ev)
        self.assertEqual(ev.id, self.ev1.id)

    def test_get_evidence_not_found(self):
        """Evidence không tồn tại -> None."""
        result = get_evidence(self.db, "EVD-NONEXISTENT")
        self.assertIsNone(result)

    def test_list_case_evidence_by_case(self):
        """List Evidence theo Case, không lấy của Case khác."""
        case2, _ = make_case_and_task(self.db, "IN_PROGRESS")
        create_evidence(self.db, case_id=case2.id, uploaded_by="lan", note="Case 2")

        evs_case1 = list_case_evidence(self.db, case_id=self.case.id)
        self.assertEqual(len(evs_case1), 2)
        self.assertTrue(all(e.case_id == self.case.id for e in evs_case1))

        evs_case2 = list_case_evidence(self.db, case_id=case2.id)
        self.assertEqual(len(evs_case2), 1)

    def test_list_case_evidence_filter_task(self):
        """List Evidence lọc theo task_id."""
        evs_task = list_case_evidence(self.db, case_id=self.case.id, task_id=self.task.id)
        self.assertEqual(len(evs_task), 1)
        self.assertEqual(evs_task[0].id, self.ev1.id)

    def test_list_case_evidence_pagination(self):
        """Pagination limit/offset hoạt động đúng."""
        create_evidence(self.db, case_id=self.case.id, uploaded_by="lan", note="Extra")
        evs = list_case_evidence(self.db, case_id=self.case.id, limit=2, offset=1)
        self.assertEqual(len(evs), 2)

    def test_list_case_evidence_case_not_found(self):
        """Case không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            list_case_evidence(self.db, case_id="CASE-NONEXISTENT")

    def test_list_case_evidence_task_wrong_case(self):
        """task_id không thuộc Case -> ServiceValidationError."""
        case2, task2 = make_case_and_task(self.db, "IN_PROGRESS")
        with self.assertRaises(ServiceValidationError):
            list_case_evidence(
                self.db, case_id=self.case.id, task_id=task2.id,
            )

class TestRecordFieldUpdate(unittest.TestCase):
    """Tests cho record_field_update (Orchestration Evidence + Event)."""

    def setUp(self):
        self.db = make_session()
        self.case, self.task = make_case_and_task(self.db, "IN_PROGRESS")

    def tearDown(self):
        self.db.close()

    def test_record_field_update_full_flow(self):
        """Tạo Evidence + Event EVIDENCE_ADDED cùng giao dịch."""
        result = record_field_update(
            self.db,
            case_id=self.case.id,
            task_id=self.task.id,
            file_path="evidence/CASE-104/demo.jpg",
            note="Kiểm tra máy A",
            uploaded_by="technician_lan",
        )
        self.assertIsNotNone(result["evidence"].id)
        self.assertTrue(result["evidence"].id.startswith("EVD-"))
        self.assertIsNotNone(result["event"].id)
        self.assertTrue(result["event"].id.startswith("EVT-"))
        self.assertEqual(result["event"].action, "EVIDENCE_ADDED")
        self.assertEqual(result["event"].details["evidence_id"], result["evidence"].id)
        self.assertEqual(result["event"].details["task_id"], self.task.id)
        self.assertTrue(result["event"].details["has_file"])
        self.assertTrue(result["event"].details["has_note"])

    def test_record_field_update_note_only(self):
        """Chỉ note -> vẫn tạo Evidence + Event."""
        result = record_field_update(
            self.db,
            case_id=self.case.id,
            note="Ghi chú hiện trường",
            uploaded_by="technician_lan",
        )
        self.assertIsNotNone(result["evidence"])
        self.assertEqual(result["event"].action, "EVIDENCE_ADDED")

    def test_record_field_update_event_not_duplicate(self):
        """Chỉ có 1 Event EVIDENCE_ADDED sau record_field_update."""
        result = record_field_update(
            self.db,
            case_id=self.case.id,
            note="nội dung",
            uploaded_by="lan",
        )
        count = self.db.query(Event).filter(
            Event.action == "EVIDENCE_ADDED",
            Event.case_id == self.case.id,
        ).count()
        self.assertEqual(count, 1)

    def test_record_field_update_case_not_found(self):
        """Case không tồn tại -> NotFoundError, không ghi gì."""
        events_before = self.db.query(Event).count()
        with self.assertRaises(NotFoundError):
            record_field_update(
                self.db,
                case_id="CASE-NONEXISTENT",
                note="nội dung",
                uploaded_by="lan",
            )
        events_after = self.db.query(Event).count()
        self.assertEqual(events_before, events_after)

    def test_record_field_update_invalid_content(self):
        """file_path=None và note=None -> ServiceValidationError, không ghi gì."""
        events_before = self.db.query(Event).count()
        with self.assertRaises(ServiceValidationError):
            record_field_update(
                self.db,
                case_id=self.case.id,
                uploaded_by="lan",
                file_path=None,
                note=None,
            )
        events_after = self.db.query(Event).count()
        self.assertEqual(events_before, events_after)

    def test_record_field_update_cross_case_task(self):
        """Task thuộc Case khác -> ServiceValidationError."""
        case2, task2 = make_case_and_task(self.db, "IN_PROGRESS")
        events_before = self.db.query(Event).count()
        with self.assertRaises(ServiceValidationError):
            record_field_update(
                self.db,
                case_id=self.case.id,
                task_id=task2.id,
                note="nội dung",
                uploaded_by="lan",
            )
        events_after = self.db.query(Event).count()
        self.assertEqual(events_before, events_after)


if __name__ == "__main__":
    unittest.main()