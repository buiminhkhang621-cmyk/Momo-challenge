"""
Unit tests cho D4 Workflow & Approval services.

Chạy: python -m unittest backend.tests.test_workflow_approval -v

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
from backend.models.evidence import Evidence
from backend.models.resolution import Resolution
from backend.services.case_service import create_case
from backend.services.task_service import create_task
from backend.services.source_service import add_source
from backend.services.workflow_service import (
    change_case_status,
    change_task_status,
    InvalidStateTransition,
)
from backend.services.approval_service import (
    apply_approved_case,
    apply_approved_tasks,
)
from backend.services.errors import (
    NotFoundError,
    ServiceValidationError,
)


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


class TestWorkflowCaseStatus(unittest.TestCase):
    """Tests chuyển trạng thái Case."""

    def setUp(self):
        self.db = make_session()
        self.case = create_case(
            self.db,
            title="Workflow case",
            description="mô tả",
        )

    def tearDown(self):
        self.db.close()

    def test_case_open_to_in_progress(self):
        """OPEN -> IN_PROGRESS có Task thành công."""
        create_task(self.db, case_id=self.case.id, title="Task 1")
        result = change_case_status(
            self.db, case_id=self.case.id,
            target_status="IN_PROGRESS", actor="demo_user",
        )
        self.assertEqual(result.status, "IN_PROGRESS")

    def test_case_open_to_in_progress_no_task(self):
        """OPEN -> IN_PROGRESS không có Task -> từ chối."""
        with self.assertRaises(ServiceValidationError):
            change_case_status(
                self.db, case_id=self.case.id,
                target_status="IN_PROGRESS", actor="demo_user",
            )

    def test_case_skip_state(self):
        """OPEN -> RESOLVED (skip) -> từ chối."""
        with self.assertRaises(InvalidStateTransition):
            change_case_status(
                self.db, case_id=self.case.id,
                target_status="RESOLVED", actor="demo_user",
            )

    def test_case_duplicate_transition(self):
        """OPEN -> OPEN -> từ chối, không ghi event."""
        events_before = self.db.query(Event).count()
        with self.assertRaises(InvalidStateTransition):
            change_case_status(
                self.db, case_id=self.case.id,
                target_status="OPEN", actor="demo_user",
            )
        events_after = self.db.query(Event).count()
        self.assertEqual(events_before, events_after)

    def test_case_in_progress_to_pending_verification(self):
        """IN_PROGRESS -> PENDING_VERIFICATION khi tất cả Task DONE."""
        task = create_task(self.db, case_id=self.case.id, title="Task 1")
        change_case_status(
            self.db, case_id=self.case.id,
            target_status="IN_PROGRESS", actor="demo_user",
        )
        change_task_status(
            self.db, task_id=task.id,
            target_status="IN_PROGRESS", actor="demo_user",
        )
        change_task_status(
            self.db, task_id=task.id,
            target_status="DONE", actor="demo_user",
        )
        result = change_case_status(
            self.db, case_id=self.case.id,
            target_status="PENDING_VERIFICATION", actor="demo_user",
        )
        self.assertEqual(result.status, "PENDING_VERIFICATION")

    def test_case_in_progress_to_pending_verification_todo_task(self):
        """IN_PROGRESS -> PENDING_VERIFICATION còn Task TODO -> từ chối."""
        create_task(self.db, case_id=self.case.id, title="Task 1")
        change_case_status(
            self.db, case_id=self.case.id,
            target_status="IN_PROGRESS", actor="demo_user",
        )
        with self.assertRaises(ServiceValidationError):
            change_case_status(
                self.db, case_id=self.case.id,
                target_status="PENDING_VERIFICATION", actor="demo_user",
            )

    def test_case_closed_requires_confirmation(self):
        """RESOLVED -> CLOSED thiếu closure_confirmed -> từ chối."""
        self.case.status = "RESOLVED"
        self.db.add(self.case)
        self.db.flush()
        with self.assertRaises(ServiceValidationError):
            change_case_status(
                self.db, case_id=self.case.id,
                target_status="CLOSED", actor="demo_user",
            )

    def test_case_closed_with_confirmation(self):
        """RESOLVED -> CLOSED có closure_confirmed=True."""
        self.case.status = "RESOLVED"
        self.db.add(self.case)
        self.db.flush()
        result = change_case_status(
            self.db, case_id=self.case.id,
            target_status="CLOSED", actor="demo_user",
            closure_confirmed=True,
        )
        self.assertEqual(result.status, "CLOSED")

    def test_case_actor_empty(self):
        """Actor rỗng -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            change_case_status(
                self.db, case_id=self.case.id,
                target_status="IN_PROGRESS", actor="",
            )

    def test_case_not_found(self):
        """Case không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            change_case_status(
                self.db, case_id="CASE-NONEXISTENT",
                target_status="IN_PROGRESS", actor="demo_user",
            )


class TestWorkflowTaskStatus(unittest.TestCase):
    """Tests chuyển trạng thái Task."""

    def setUp(self):
        self.db = make_session()
        self.case = create_case(
            self.db,
            title="Task workflow case",
            description="mô tả",
        )
        create_task(self.db, case_id=self.case.id, title="Task workflow")
        change_case_status(
            self.db, case_id=self.case.id,
            target_status="IN_PROGRESS", actor="demo_user",
        )
        self.task = self.db.query(Task).filter(Task.case_id == self.case.id).first()

    def tearDown(self):
        self.db.close()

    def test_task_todo_to_in_progress(self):
        """TODO -> IN_PROGRESS thành công."""
        result = change_task_status(
            self.db, task_id=self.task.id,
            target_status="IN_PROGRESS", actor="demo_user",
        )
        self.assertEqual(result.status, "IN_PROGRESS")

    def test_task_in_progress_to_done(self):
        """IN_PROGRESS -> DONE thành công."""
        change_task_status(
            self.db, task_id=self.task.id,
            target_status="IN_PROGRESS", actor="demo_user",
        )
        result = change_task_status(
            self.db, task_id=self.task.id,
            target_status="DONE", actor="demo_user",
        )
        self.assertEqual(result.status, "DONE")

    def test_task_skip_state(self):
        """TODO -> DONE (skip) -> từ chối."""
        with self.assertRaises(InvalidStateTransition):
            change_task_status(
                self.db, task_id=self.task.id,
                target_status="DONE", actor="demo_user",
            )

    def test_task_duplicate_transition(self):
        """TODO -> TODO -> từ chối."""
        events_before = self.db.query(Event).count()
        with self.assertRaises(InvalidStateTransition):
            change_task_status(
                self.db, task_id=self.task.id,
                target_status="TODO", actor="demo_user",
            )
        events_after = self.db.query(Event).count()
        self.assertEqual(events_before, events_after)

    def test_task_case_closed(self):
        """Task khi Case CLOSED -> từ chối."""
        self.case.status = "CLOSED"
        self.db.add(self.case)
        self.db.flush()
        with self.assertRaises(ServiceValidationError):
            change_task_status(
                self.db, task_id=self.task.id,
                target_status="IN_PROGRESS", actor="demo_user",
            )

    def test_task_not_found(self):
        """Task không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            change_task_status(
                self.db, task_id="TASK-NONEXISTENT",
                target_status="IN_PROGRESS", actor="demo_user",
            )

    def test_task_actor_empty(self):
        """Actor rỗng -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            change_task_status(
                self.db, task_id=self.task.id,
                target_status="IN_PROGRESS", actor="",
            )


class TestApprovalService(unittest.TestCase):
    """Tests apply_approved_case và apply_approved_tasks."""

    def setUp(self):
        self.db = make_session()

    def tearDown(self):
        self.db.close()

    def test_apply_approved_case_full_flow(self):
        """Tạo Case + Source + Tasks + Events cùng giao dịch."""
        result = apply_approved_case(
            self.db,
            reviewed_case={
                "title": "Lỗi đóng gói",
                "description": "10 sản phẩm lỗi",
                "category": "QUALITY_ISSUE",
                "priority": "HIGH",
            },
            reviewed_tasks=[
                {"title": "Kiểm tra máy A", "assignee": "Lan", "due_date": date(2026, 11, 27)},
                {"title": "Kiểm định sản phẩm", "assignee": None, "due_date": None},
            ],
            source_type="COMPLAINT",
            source_content="Khách báo lỗi đóng gói lô PKG-104",
            actor="demo_user",
        )
        self.assertIsNotNone(result["case"].id)
        self.assertTrue(result["case"].id.startswith("CASE-"))
        self.assertEqual(result["case"].status, "OPEN")
        self.assertEqual(len(result["tasks"]), 2)
        self.assertTrue(all(t.id.startswith("TASK-") for t in result["tasks"]))
        self.assertIsNotNone(result["source"].id)
        self.assertTrue(result["source"].id.startswith("SRC-"))
        self.assertEqual(len(result["events"]), 4)  # CASE_CREATED, SOURCE_ATTACHED, 2x TASK_CREATED

    def test_apply_approved_case_invalid_priority(self):
        """Priority sai -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            apply_approved_case(
                self.db,
                reviewed_case={"title": "Case", "description": "mô tả", "priority": "INVALID"},
                reviewed_tasks=[],
                source_type="COMPLAINT",
                source_content="nội dung",
                actor="demo_user",
            )

    def test_apply_approved_tasks_case_not_found(self):
        """Case không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            apply_approved_tasks(
                self.db,
                case_id="CASE-NONEXISTENT",
                reviewed_tasks=[{"title": "Task"}],
                source_type="COMPLAINT",
                source_content="nội dung",
                actor="demo_user",
            )

    def test_apply_approved_tasks_case_resolved(self):
        """Case RESOLVED -> không thêm task."""
        case = create_case(self.db, title="Resolved case", description="mô tả")
        case.status = "RESOLVED"
        self.db.add(case)
        self.db.flush()
        with self.assertRaises(ServiceValidationError):
            apply_approved_tasks(
                self.db,
                case_id=case.id,
                reviewed_tasks=[{"title": "Task mới"}],
                source_type="COMPLAINT",
                source_content="nội dung",
                actor="demo_user",
            )

    def test_transaction_rollback_on_task_validation(self):
        """Task thứ 2 sai -> rollback tất cả, không lưu Case/Task/Source/Event."""
        case_count_before = self.db.query(Case).count()
        event_count_before = self.db.query(Event).count()
        try:
            apply_approved_case(
                self.db,
                reviewed_case={"title": "Case", "description": "mô tả"},
                reviewed_tasks=[
                    {"title": "Task 1", "assignee": "Lan"},
                    {"title": "", "assignee": "Huy"},  # title rỗng -> lỗi
                ],
                source_type="COMPLAINT",
                source_content="nội dung",
                actor="demo_user",
            )
        except ServiceValidationError:
            self.db.rollback()
        case_count_after = self.db.query(Case).count()
        event_count_after = self.db.query(Event).count()
        self.assertEqual(case_count_after, case_count_before)
        self.assertEqual(event_count_after, event_count_before)

    def test_approval_no_duplicate_events(self):
        """Mỗi action chỉ có 1 Event sau apply_approved_case."""
        result = apply_approved_case(
            self.db,
            reviewed_case={"title": "Case", "description": "mô tả"},
            reviewed_tasks=[{"title": "Task 1"}],
            source_type="COMPLAINT",
            source_content="nội dung",
            actor="demo_user",
        )
        case_created_count = self.db.query(Event).filter(
            Event.action == "CASE_CREATED",
            Event.case_id == result["case"].id,
        ).count()
        source_attached_count = self.db.query(Event).filter(
            Event.action == "SOURCE_ATTACHED",
            Event.case_id == result["case"].id,
        ).count()
        task_created_count = self.db.query(Event).filter(
            Event.action == "TASK_CREATED",
            Event.case_id == result["case"].id,
        ).count()
        self.assertEqual(case_created_count, 1)
        self.assertEqual(source_attached_count, 1)
        self.assertEqual(task_created_count, 1)


if __name__ == "__main__":
    unittest.main()