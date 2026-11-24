"""
Unit tests cho D6 Resolution Service & Operational Memory (P0: Resolution).

Chạy: python -m unittest backend.tests.test_resolution -v

Dùng SQLite in-memory, không đụng file backend/data/flowops.db.
"""

import unittest
from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.models import Base
from backend.models.case import Case
from backend.models.task import Task
from backend.models.event import Event
from backend.models.evidence import Evidence
from backend.models.resolution import Resolution
from backend.services.case_service import create_case
from backend.services.task_service import create_task
from backend.services.workflow_service import (
    change_case_status,
    change_task_status,
)
from backend.services.evidence_service import create_evidence
from backend.services.resolution_service import (
    create_verified_resolution,
    get_case_resolution,
    verify_and_resolve_case,
)
from backend.services.errors import NotFoundError, ServiceValidationError, ConflictError


def utc_now():
    return datetime.now(timezone.utc)


def make_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    return SessionLocal()


def make_resolved_ready_case(db):
    """Tạo Case đang PENDING_VERIFICATION, có Task và Evidence."""
    case = create_case(db, title="Case resolution", description="mô tả")
    task = create_task(db, case_id=case.id, title="Task resolution")
    change_case_status(db, case_id=case.id, target_status="IN_PROGRESS", actor="demo_user")
    change_task_status(db, task_id=task.id, target_status="IN_PROGRESS", actor="demo_user")
    change_task_status(db, task_id=task.id, target_status="DONE", actor="demo_user")
    change_case_status(db, case_id=case.id, target_status="PENDING_VERIFICATION", actor="demo_user")
    create_evidence(db, case_id=case.id, uploaded_by="lan", note="Ảnh hiện trường")
    return case, task


class TestCreateVerifiedResolution(unittest.TestCase):
    """Tests cho create_verified_resolution."""

    def setUp(self):
        self.db = make_session()

    def tearDown(self):
        self.db.close()

    def test_create_verified_resolution_case_not_found(self):
        """Case không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            create_verified_resolution(
                self.db, case_id="CASE-NONEXISTENT",
                summary="nội dung", actor="lan",
            )

    def test_create_verified_resolution_wrong_status(self):
        """Case OPEN/IN_PROGRESS -> ConflictError, không tạo Resolution."""
        for status in ("OPEN", "IN_PROGRESS"):
            case, _ = make_resolved_ready_case(self.db)
            case.status = status
            self.db.add(case)
            self.db.flush()
            with self.assertRaises(ConflictError):
                create_verified_resolution(
                    self.db, case_id=case.id, summary="nội dung", actor="lan",
                )
            count = self.db.query(Event).filter(
                Event.action == "CASE_RESOLVED",
                Event.case_id == case.id,
            ).count()
            self.assertEqual(count, 0)

    def test_create_verified_resolution_no_task(self):
        """PENDING_VERIFICATION không có Task -> ConflictError."""
        case = create_case(self.db, title="No task", description="mô tả")
        case.status = "PENDING_VERIFICATION"
        self.db.add(case)
        self.db.flush()
        with self.assertRaises(ConflictError):
            create_verified_resolution(
                self.db, case_id=case.id, summary="nội dung", actor="lan",
            )

    def test_create_verified_resolution_task_not_done(self):
        """Còn Task TODO -> ConflictError."""
        case = create_case(self.db, title="Task not done", description="mô tả")
        task = create_task(self.db, case_id=case.id, title="Task 1")
        change_case_status(self.db, case_id=case.id, target_status="IN_PROGRESS", actor="demo_user")
        # Vẫn để task ở TODO, chuyển case thẳng sang PENDING_VERIFICATION sẽ bị workflow chặn,
        # nên ta đổi status bằng gán trực tiếp để test rule resolution
        case.status = "PENDING_VERIFICATION"
        self.db.add(case)
        self.db.flush()
        with self.assertRaises(ConflictError):
            create_verified_resolution(
                self.db, case_id=case.id, summary="nội dung", actor="lan",
            )

    def test_create_verified_resolution_no_evidence(self):
        """PENDING_VERIFICATION nhưng không có Evidence -> ConflictError."""
        case = create_case(self.db, title="No evidence", description="mô tả")
        task = create_task(self.db, case_id=case.id, title="Task 1")
        change_case_status(self.db, case_id=case.id, target_status="IN_PROGRESS", actor="demo_user")
        change_task_status(self.db, task_id=task.id, target_status="IN_PROGRESS", actor="demo_user")
        change_task_status(self.db, task_id=task.id, target_status="DONE", actor="demo_user")
        change_case_status(self.db, case_id=case.id, target_status="PENDING_VERIFICATION", actor="demo_user")
        with self.assertRaises(ConflictError):
            create_verified_resolution(
                self.db, case_id=case.id, summary="nội dung", actor="lan",
            )

    def test_create_verified_resolution_empty_summary(self):
        """Summary rỗng/trắng -> ServiceValidationError."""
        case, _ = make_resolved_ready_case(self.db)
        with self.assertRaises(ServiceValidationError):
            create_verified_resolution(
                self.db, case_id=case.id, summary="   ", actor="lan",
            )

    def test_create_verified_resolution_empty_actor(self):
        """Actor rỗng/trắng -> ServiceValidationError."""
        case, _ = make_resolved_ready_case(self.db)
        with self.assertRaises(ServiceValidationError):
            create_verified_resolution(
                self.db, case_id=case.id, summary="nội dung", actor="   ",
            )

    def test_create_verified_resolution_duplicate(self):
        """Đã có Resolution -> ConflictError, không tạo thứ hai."""
        case, _ = make_resolved_ready_case(self.db)
        create_verified_resolution(
            self.db, case_id=case.id, summary="nội dung", actor="lan",
        )
        with self.assertRaises(ConflictError):
            create_verified_resolution(
                self.db, case_id=case.id, summary="nội dung khác", actor="lan",
            )

    def test_create_verified_resolution_success(self):
        """Case PENDING_VERIFICATION + Task DONE + Evidence -> Resolution."""
        case, _ = make_resolved_ready_case(self.db)
        res = create_verified_resolution(
            self.db,
            case_id=case.id,
            summary="Đã thay màng máy A, kiểm tra mẫu đạt yêu cầu.",
            actor="quality_reviewer_huy",
            customer_reply_draft="Chúng tôi đã kiểm tra lô PKG-104.",
        )
        self.assertIsNotNone(res.id)
        self.assertTrue(res.id.startswith("RES-"))
        self.assertEqual(res.case_id, case.id)
        self.assertEqual(res.summary, "Đã thay màng máy A, kiểm tra mẫu đạt yêu cầu.")
        self.assertEqual(res.verified_by, "quality_reviewer_huy")
        self.assertIsNotNone(res.verified_at)
        self.assertEqual(res.customer_reply_draft, "Chúng tôi đã kiểm tra lô PKG-104.")

    def test_create_verified_resolution_verified_at_utc(self):
        """verified_at lấy từ clock server, có tzinfo UTC."""
        case, _ = make_resolved_ready_case(self.db)
        before = utc_now()
        res = create_verified_resolution(
            self.db, case_id=case.id, summary="s", actor="lan",
        )
        after = utc_now()
        self.assertIsNotNone(res.verified_at.tzinfo)
        self.assertTrue(before <= res.verified_at <= after)
class TestGetCaseResolution(unittest.TestCase):
    """Tests cho get_case_resolution."""

    def setUp(self):
        self.db = make_session()

    def tearDown(self):
        self.db.close()

    def test_get_case_resolution_valid(self):
        """Lấy Resolution hợp lệ của Case."""
        case, _ = make_resolved_ready_case(self.db)
        res = create_verified_resolution(
            self.db, case_id=case.id, summary="nội dung", actor="lan",
        )
        result = get_case_resolution(self.db, case_id=case.id)
        self.assertIsNotNone(result)
        self.assertEqual(result.id, res.id)

    def test_get_case_resolution_none(self):
        """Case tồn tại nhưng chưa có Resolution -> None."""
        case, _ = make_resolved_ready_case(self.db)
        result = get_case_resolution(self.db, case_id=case.id)
        self.assertIsNone(result)

    def test_get_case_resolution_case_not_found(self):
        """Case không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            get_case_resolution(self.db, case_id="CASE-NONEXISTENT")


class TestVerifyAndResolveCase(unittest.TestCase):
    """Tests cho verify_and_resolve_case (orchestration)."""

    def setUp(self):
        self.db = make_session()

    def tearDown(self):
        self.db.close()

    def test_verify_and_resolve_case_full_flow(self):
        """Tạo Resolution + chuyển RESOLVED + ghi 1 event CASE_RESOLVED."""
        case, _ = make_resolved_ready_case(self.db)
        events_before = self.db.query(Event).count()
        result = verify_and_resolve_case(
            self.db,
            case_id=case.id,
            summary="Đã xử lý xong.",
            actor="quality_reviewer_huy",
            customer_reply_draft="Draft reply.",
        )
        self.assertEqual(result["case"].status, "RESOLVED")
        self.assertIsNotNone(result["resolution"].id)
        self.assertEqual(result["resolution"].verified_by, "quality_reviewer_huy")
        self.assertEqual(result["resolution"].customer_reply_draft, "Draft reply.")

        events_after = self.db.query(Event).count()
        self.assertEqual(events_after - events_before, 1)
        evt = self.db.query(Event).filter(
            Event.action == "CASE_RESOLVED", Event.case_id == case.id
        ).one()
        self.assertEqual(evt.details["from"], "PENDING_VERIFICATION")
        self.assertEqual(evt.details["to"], "RESOLVED")

    def test_verify_and_resolve_case_no_duplicate_resolved_event(self):
        """Chính xác 1 event CASE_RESOLVED sau verify_and_resolve_case."""
        case, _ = make_resolved_ready_case(self.db)
        verify_and_resolve_case(
            self.db, case_id=case.id, summary="nội dung", actor="lan",
        )
        count = self.db.query(Event).filter(
            Event.action == "CASE_RESOLVED", Event.case_id == case.id,
        ).count()
        self.assertEqual(count, 1)

    def test_verify_and_resolve_case_case_not_found(self):
        """Case không tồn tại -> NotFoundError, không ghi gì."""
        events_before = self.db.query(Event).count()
        with self.assertRaises(NotFoundError):
            verify_and_resolve_case(
                self.db, case_id="CASE-NONEXISTENT",
                summary="nội dung", actor="lan",
            )
        events_after = self.db.query(Event).count()
        self.assertEqual(events_before, events_after)

    def test_verify_and_resolve_case_invalid_status(self):
        """Case không ở PENDING_VERIFICATION -> ConflictError, không ghi gì."""
        case = create_case(self.db, title="Not ready", description="mô tả")
        create_task(self.db, case_id=case.id, title="Task 1")
        change_case_status(self.db, case_id=case.id, target_status="IN_PROGRESS", actor="demo_user")
        events_before = self.db.query(Event).count()
        with self.assertRaises(ConflictError):
            verify_and_resolve_case(
                self.db, case_id=case.id, summary="nội dung", actor="lan",
            )
        events_after = self.db.query(Event).count()
        self.assertEqual(events_before, events_after)

    def test_verify_and_resolve_case_empty_summary(self):
        """Summary trống -> ServiceValidationError, không ghi gì."""
        case, _ = make_resolved_ready_case(self.db)
        events_before = self.db.query(Event).count()
        with self.assertRaises(ServiceValidationError):
            verify_and_resolve_case(
                self.db, case_id=case.id, summary="   ", actor="lan",
            )
        events_after = self.db.query(Event).count()
        self.assertEqual(events_before, events_after)

    def test_verify_and_resolve_case_note_only_evidence(self):
        """Evidence chỉ note (không ảnh) vẫn đủ điều kiện resolve."""
        case, _ = make_resolved_ready_case(self.db)
        self.db.query(Evidence).delete()
        self.db.flush()
        create_evidence(self.db, case_id=case.id, uploaded_by="lan", note="Ghi chú")
        result = verify_and_resolve_case(
            self.db, case_id=case.id, summary="nội dung", actor="lan",
        )
        self.assertEqual(result["case"].status, "RESOLVED")
        self.assertEqual(result["case"].status, "RESOLVED")


class TestRollbackAndClose(unittest.TestCase):
    """Tests rollback và chuyển RESOLVED -> CLOSED qua D4."""

    def setUp(self):
        self.db = make_session()

    def tearDown(self):
        self.db.close()

    def test_rollback_does_not_persist_resolution(self):
        """Nếu caller rollback sau flush, Resolution biến mất."""
        case, _ = make_resolved_ready_case(self.db)
        try:
            verify_and_resolve_case(
                self.db, case_id=case.id, summary="nội dung", actor="lan",
            )
            self.db.rollback()
        except Exception:
            self.db.rollback()
        resolutions = self.db.query(Resolution).filter(
            Resolution.case_id == case.id
        ).all()
        self.assertEqual(len(resolutions), 0)

    def test_resolved_to_closed_with_confirmation(self):
        """RESOLVED -> CLOSED qua D4 với closure_confirmed=True."""
        case, _ = make_resolved_ready_case(self.db)
        verify_and_resolve_case(
            self.db, case_id=case.id, summary="nội dung", actor="lan",
        )
        result = change_case_status(
            self.db,
            case_id=case.id,
            target_status="CLOSED",
            actor="lan",
            closure_confirmed=True,
        )
        self.assertEqual(result.status, "CLOSED")

    def test_resolved_to_closed_without_confirmation_rejected(self):
        """RESOLVED -> CLOSED thiếu closure_confirmed -> từ chối."""
        case, _ = make_resolved_ready_case(self.db)
        verify_and_resolve_case(
            self.db, case_id=case.id, summary="nội dung", actor="lan",
        )
        from backend.services.errors import ServiceValidationError
        with self.assertRaises(ServiceValidationError):
            change_case_status(
                self.db,
                case_id=case.id,
                target_status="CLOSED",
                actor="lan",
            )

    def test_case_detail_includes_resolution(self):
        """Case Detail D3 trả Resolution."""
        from backend.services.case_detail_service import get_case_detail
        case, _ = make_resolved_ready_case(self.db)
        verify_and_resolve_case(
            self.db, case_id=case.id, summary="nội dung", actor="lan",
        )
        detail = get_case_detail(self.db, case_id=case.id)
        self.assertIsNotNone(detail["resolution"])
        self.assertEqual(detail["resolution"].case_id, case.id)


if __name__ == "__main__":
    unittest.main()