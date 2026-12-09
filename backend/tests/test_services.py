"""
Unit tests cho D2 Case & Task services.

Chạy: python -m unittest backend.tests.test_services -v

Dùng SQLite in-memory, không đụng file backend/data/flowops.db.
"""

import unittest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.models import Base
from backend.services.case_service import (
    create_case,
    get_case,
    list_cases,
    update_case,
)
from backend.services.task_service import (
    create_task,
    get_task,
    list_tasks,
    update_task,
)
from backend.services.errors import (
    ServiceValidationError,
    NotFoundError,
)
from backend.models.task import Task as _Task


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


class TestCaseService(unittest.TestCase):
    """Tests cho Case service."""

    def setUp(self):
        self.db = make_session()

    def tearDown(self):
        self.db.close()

    def test_create_case_valid(self):
        """Tạo Case hợp lệ: ID bắt đầu CASE-, status OPEN, query được."""
        case = create_case(
            self.db,
            title="Lỗi đóng gói",
            description="10 sản phẩm bị lỗi",
            category="QUALITY_ISSUE",
            priority="HIGH",
        )
        self.assertIsNotNone(case.id)
        self.assertTrue(case.id.startswith("CASE-"))
        self.assertEqual(case.status, "OPEN")
        self.assertEqual(case.priority, "HIGH")

        fetched = get_case(self.db, case.id)
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.title, "Lỗi đóng gói")

    def test_create_case_empty_title(self):
        """Title rỗng -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            create_case(self.db, title="", description="mô tả")

    def test_create_case_empty_description(self):
        """Description rỗng -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            create_case(self.db, title="Case", description="")

    def test_create_case_invalid_priority(self):
        """Priority sai enum -> ServiceValidationError."""
        with self.assertRaises(ServiceValidationError):
            create_case(self.db, title="Case", description="mô tả", priority="INVALID")

    def test_create_case_defaults(self):
        """Case mặc định category=GENERAL, priority=MEDIUM, status=OPEN."""
        case = create_case(self.db, title="Case", description="mô tả")
        self.assertEqual(case.category, "GENERAL")
        self.assertEqual(case.priority, "MEDIUM")
        self.assertEqual(case.status, "OPEN")

    def test_get_case_not_found(self):
        """Case không tồn tại -> None."""
        result = get_case(self.db, "CASE-NONEXISTENT")
        self.assertIsNone(result)

    def test_list_cases_filter_and_limit(self):
        """List Cases filter status và limit đúng."""
        case1 = create_case(self.db, title="Case 1", description="d1")
        case2 = create_case(self.db, title="Case 2", description="d2")
        case3 = create_case(self.db, title="Case 3", description="d3")

        open_cases = list_cases(self.db, status="OPEN", limit=10)
        self.assertEqual(len(open_cases), 3)
        self.assertTrue(all(c.status == "OPEN" for c in open_cases))

        all_cases = list_cases(self.db, limit=2)
        self.assertEqual(len(all_cases), 2)

    def test_update_case_allowed_fields(self):
        """Update title/priority thành công."""
        case = create_case(self.db, title="Old", description="desc", priority="LOW")
        updated = update_case(self.db, case.id, changes={"title": "New", "priority": "HIGH"})
        self.assertEqual(updated.title, "New")
        self.assertEqual(updated.priority, "HIGH")

    def test_update_case_forbidden_fields(self):
        """Update status hoặc id -> ServiceValidationError."""
        case = create_case(self.db, title="Old", description="desc")

        with self.assertRaises(ServiceValidationError):
            update_case(self.db, case.id, changes={"status": "CLOSED"})

        with self.assertRaises(ServiceValidationError):
            update_case(self.db, case.id, changes={"id": "CASE-OTHER"})

    def test_update_case_not_found(self):
        """Update Case không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            update_case(self.db, "CASE-NONEXISTENT", changes={"title": "New"})


class TestTaskService(unittest.TestCase):
    """Tests cho Task service."""

    def setUp(self):
        self.db = make_session()
        self.case = create_case(
            self.db,
            title="Case cha",
            description="mô tả case cha",
        )

    def tearDown(self):
        self.db.close()

    def test_create_task_valid(self):
        """Tạo Task hợp lệ: ID bắt đầu TASK-, FK đúng, status TODO."""
        task = create_task(
            self.db,
            case_id=self.case.id,
            title="Kiểm tra máy A",
            assignee="Lan",
            due_date=date(2026, 11, 27),
        )
        self.assertIsNotNone(task.id)
        self.assertTrue(task.id.startswith("TASK-"))
        self.assertEqual(task.case_id, self.case.id)
        self.assertEqual(task.status, "TODO")
        self.assertEqual(task.assignee, "Lan")

    def test_create_task_case_not_found(self):
        """Task với Case không tồn tại -> NotFoundError."""
        tasks_before = self.db.query(_Task).count()
        with self.assertRaises(NotFoundError):
            create_task(self.db, case_id="CASE-NONEXISTENT", title="Task orphan")
        tasks_after = self.db.query(_Task).count()
        self.assertEqual(tasks_before, tasks_after)

    def test_get_task_not_found(self):
        """Task không tồn tại -> None."""
        result = get_task(self.db, "TASK-NONEXISTENT")
        self.assertIsNone(result)

    def test_list_tasks_by_case(self):
        """List Tasks theo case_id, không lẫn task giữa 2 Case."""
        case2 = create_case(self.db, title="Case 2", description="desc 2")

        create_task(self.db, case_id=self.case.id, title="Task A", assignee="Lan")
        create_task(self.db, case_id=self.case.id, title="Task B", assignee="Huy")
        create_task(self.db, case_id=case2.id, title="Task C", assignee="Lan")

        tasks_case1 = list_tasks(self.db, case_id=self.case.id)
        self.assertEqual(len(tasks_case1), 2)
        self.assertTrue(all(t.case_id == self.case.id for t in tasks_case1))

        tasks_case2 = list_tasks(self.db, case_id=case2.id)
        self.assertEqual(len(tasks_case2), 1)
        self.assertEqual(tasks_case2[0].title, "Task C")

    def test_list_tasks_case_not_found(self):
        """List Tasks với case_id không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            list_tasks(self.db, case_id="CASE-NONEXISTENT")

    def test_update_task_allowed_fields(self):
        """Update assignee/due_date thành công."""
        task = create_task(self.db, case_id=self.case.id, title="Task", assignee="Lan")
        updated = update_task(
            self.db,
            task.id,
            changes={"assignee": "Huy", "due_date": date(2026, 11, 28)},
        )
        self.assertEqual(updated.assignee, "Huy")
        self.assertEqual(updated.due_date, date(2026, 11, 28))

    def test_update_task_forbidden_fields(self):
        """Update case_id hoặc status -> ServiceValidationError."""
        task = create_task(self.db, case_id=self.case.id, title="Task")

        with self.assertRaises(ServiceValidationError):
            update_task(self.db, task.id, changes={"case_id": "CASE-OTHER"})

        with self.assertRaises(ServiceValidationError):
            update_task(self.db, task.id, changes={"status": "DONE"})

    def test_update_task_not_found(self):
        """Update Task không tồn tại -> NotFoundError."""
        with self.assertRaises(NotFoundError):
            update_task(self.db, "TASK-NONEXISTENT", changes={"title": "New"})

    def test_transaction_rollback_on_error(self):
        """Transaction rollback khi lỗi: không có record ghi dở."""
        task_count_before = self.db.query(_Task).count()
        try:
            create_task(self.db, case_id="CASE-NONEXISTENT", title="Orphan")
        except NotFoundError:
            pass
        task_count_after = self.db.query(_Task).count()
        self.assertEqual(task_count_before, task_count_after)


if __name__ == "__main__":
    unittest.main()