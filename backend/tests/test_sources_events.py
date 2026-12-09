"""
Unit tests cho D3 Source, Event & Case Detail services.

Chạy: python -m unittest backend.tests.test_sources_events -v

Dùng SQLite in-memory, không đụng file backend/data/flowops.db.
"""

import unittest
import json
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.models import Base
from backend.services.case_service import create_case, get_case
from backend.services.task_service import create_task
from backend.services.source_service import add_source, list_sources
from backend.services.event_service import log_event, list_case_events
from backend.services.case_detail_service import get_case_detail
from backend.services.errors import ServiceValidationError, NotFoundError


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


class TestSourceService(unittest.TestCase):
    """Tests cho Source service."""

    def setUp(self):
        self.db = make_session()
        self.case = create_case(
            self.db,
            title="Case test source",
            description="mô tả",
        )

    def tearDown(self):
        self.db.close()

    def test_add_source_valid(self):
        """Add Source hợp lệ: ID bắt đầu SRC-, FK đúng, content không đổi."""
        source = add_source(
            self.db,
            case_id=self.case.id,
            source_type="COMPLAINT",
            content="Khách báo lỗi đóng gói lô PKG-104.",
        )
        self.assertIsNotNone(source.id)
        self.assertTrue(source.id.startswith("SRC-"))
        self.assertEqual(source.case_id, self.case.id)
        self.assertEqual(source.source_type, "COMPLAINT")
        self.assertEqual(source.content, "Khách báo lỗi đóng gói lô PKG-104.")

    def test_add_source_case_not_found(self):
        """Add Source vào Case không tồn tại -> NotFoundError."""
        from backend.models.source import Source
        sources_before = self.db.query(Source).count()
        with self.assertRaises(NotFoundError):
            add_source(self.db, case_id="CASE-NONEXISTENT", source_type="CHAT", content="nội dung")
        sources_after = self.db.query(Source).count()
        self.assertEqual(sources_before, sources_after)

    def test_add_source_invalid_type(self):
        """Source type ngoài enum -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            add_source(self.db, case_id=self.case.id, source_type="EMAIL", content="nội dung")

    def test_add_source_empty_content(self):
        """Source content chỉ có khoảng trắng -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            add_source(self.db, case_id=self.case.id, source_type="CHAT", content="   ")

    def test_list_sources_by_case(self):
        """List Sources theo Case, không lẫn giữa 2 Case, thứ tự ổn định."""
        case2 = create_case(self.db, title="Case 2", description="desc 2")

        s1 = add_source(self.db, case_id=self.case.id, source_type="COMPLAINT", content="Nguồn 1")
        s2 = add_source(self.db, case_id=self.case.id, source_type="CHAT", content="Nguồn 2")
        add_source(self.db, case_id=case2.id, source_type="FIELD_NOTE", content="Nguồn 3")

        sources_case1 = list_sources(self.db, case_id=self.case.id)
        self.assertEqual(len(sources_case1), 2)
        self.assertEqual(sources_case1[0].id, s1.id)
        self.assertEqual(sources_case1[1].id, s2.id)
        self.assertTrue(all(s.case_id == self.case.id for s in sources_case1))

        sources_case2 = list_sources(self.db, case_id=case2.id)
        self.assertEqual(len(sources_case2), 1)
        self.assertEqual(sources_case2[0].content, "Nguồn 3")

    def test_list_sources_case_not_found(self):
        """List Sources với case_id không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            list_sources(self.db, case_id="CASE-NONEXISTENT")


class TestEventService(unittest.TestCase):
    """Tests cho Event service."""

    def setUp(self):
        self.db = make_session()
        self.case = create_case(
            self.db,
            title="Case test event",
            description="mô tả",
        )

    def tearDown(self):
        self.db.close()

    def test_log_event_valid(self):
        """Log Event hợp lệ: ID bắt đầu EVT-, đúng case/actor/action."""
        event = log_event(
            self.db,
            case_id=self.case.id,
            actor="demo_user",
            action="CASE_CREATED",
            details={"source_id": "SRC-001"},
        )
        self.assertIsNotNone(event.id)
        self.assertTrue(event.id.startswith("EVT-"))
        self.assertEqual(event.case_id, self.case.id)
        self.assertEqual(event.actor, "demo_user")
        self.assertEqual(event.action, "CASE_CREATED")
        self.assertEqual(event.details, {"source_id": "SRC-001"})

    def test_log_event_empty_actor(self):
        """Event actor rỗng -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            log_event(self.db, case_id=self.case.id, actor="", action="CASE_CREATED")

    def test_log_event_empty_action(self):
        """Event action rỗng -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            log_event(self.db, case_id=self.case.id, actor="user", action="")

    def test_log_event_details_not_serializable(self):
        """Event details không JSON serializable -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            log_event(self.db, case_id=self.case.id, actor="user", action="TEST", details={"x": set([1, 2])})

    def test_list_case_events_by_case(self):
        """List Events theo Case, không lẫn Case, đúng thứ tự."""
        case2 = create_case(self.db, title="Case 2", description="desc 2")

        e1 = log_event(self.db, case_id=self.case.id, actor="user", action="CASE_CREATED")
        e2 = log_event(self.db, case_id=self.case.id, actor="user", action="TASK_CREATED")
        log_event(self.db, case_id=case2.id, actor="user", action="CASE_CREATED")

        events_case1 = list_case_events(self.db, case_id=self.case.id)
        self.assertEqual(len(events_case1), 2)
        self.assertEqual(events_case1[0].id, e1.id)
        self.assertEqual(events_case1[1].id, e2.id)
        self.assertTrue(all(e.case_id == self.case.id for e in events_case1))

        events_case2 = list_case_events(self.db, case_id=case2.id)
        self.assertEqual(len(events_case2), 1)

    def test_list_case_events_case_not_found(self):
        """List Events với case_id không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            list_case_events(self.db, case_id="CASE-NONEXISTENT")


class TestCaseDetailService(unittest.TestCase):
    """Tests cho Case Detail service."""

    def setUp(self):
        self.db = make_session()
        self.case = create_case(
            self.db,
            title="Case detail test",
            description="mô tả case detail",
        )
        self.task = create_task(
            self.db,
            case_id=self.case.id,
            title="Task detail",
            assignee="Lan",
        )
        self.source = add_source(
            self.db,
            case_id=self.case.id,
            source_type="COMPLAINT",
            content="Khách báo lỗi.",
        )
        self.event = log_event(
            self.db,
            case_id=self.case.id,
            actor="demo_user",
            action="CASE_CREATED",
            details={"source_id": self.source.id},
        )

    def tearDown(self):
        self.db.close()

    def test_get_case_detail_valid(self):
        """Get Case Detail có đầy đủ Case, Task, Source, Event; evidence=[], resolution=None."""
        detail = get_case_detail(self.db, case_id=self.case.id)
        self.assertIsNotNone(detail["case"])
        self.assertEqual(detail["case"].id, self.case.id)
        self.assertEqual(len(detail["tasks"]), 1)
        self.assertEqual(detail["tasks"][0].id, self.task.id)
        self.assertEqual(len(detail["sources"]), 1)
        self.assertEqual(detail["sources"][0].id, self.source.id)
        self.assertEqual(len(detail["events"]), 1)
        self.assertEqual(detail["events"][0].id, self.event.id)
        self.assertEqual(detail["evidence"], [])
        self.assertIsNone(detail["resolution"])

    def test_get_case_detail_not_found(self):
        """Get Case Detail với ID sai -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            get_case_detail(self.db, case_id="CASE-NONEXISTENT")

    def test_get_case_detail_not_mix_cases(self):
        """Case Detail không lẫn dữ liệu Case khác."""
        case2 = create_case(self.db, title="Case 2", description="desc 2")
        create_task(self.db, case_id=case2.id, title="Task case2")

        detail = get_case_detail(self.db, case_id=self.case.id)
        self.assertEqual(len(detail["tasks"]), 1)
        self.assertEqual(detail["tasks"][0].id, self.task.id)
        self.assertEqual(detail["case"].id, self.case.id)


class TestTransactionRollback(unittest.TestCase):
    """Tests rollback giao dịch D3."""

    def setUp(self):
        self.db = make_session()
        self.case = create_case(
            self.db,
            title="Rollback test case",
            description="mô tả",
        )

    def tearDown(self):
        self.db.close()

    def test_rollback_all_on_error(self):
        """Case, Task, Source, Event cùng rollback khi caller rollback session."""
        from backend.models.case import Case
        from backend.models.task import Task
        from backend.models.source import Source
        from backend.models.event import Event

        # Tạo thêm case/task/source/event rồi rollback toàn bộ session
        case = create_case(self.db, title="Rollback case 2", description="mô tả")
        task = create_task(self.db, case_id=case.id, title="Rollback task")
        source = add_source(self.db, case_id=case.id, source_type="COMPLAINT", content="nội dung")
        log_event(self.db, case_id=case.id, actor="user", action="CASE_CREATED")

        # Case mới đã tồn tại trước rollback
        self.assertIsNotNone(get_case(self.db, case.id))

        # Caller rollback -> tất cả bị hủy
        self.db.rollback()

        # Sau rollback: case mới không còn tồn tại
        self.assertIsNone(get_case(self.db, case.id))
        self.assertIsNone(self.db.get(Task, task.id))
        self.assertEqual(self.db.query(Source).filter(Source.case_id == case.id).count(), 0)
        self.assertEqual(self.db.query(Event).filter(Event.case_id == case.id).count(), 0)


if __name__ == "__main__":
    unittest.main()