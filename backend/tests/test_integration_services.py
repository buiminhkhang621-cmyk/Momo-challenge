"""D7 service-level integration tests for FlowOps AI (Backend 2-A).

Run from the repository root:
    python -m unittest backend.tests.test_integration_services -v

Covers real SQLAlchemy services and a real in-memory SQLite database.
AI output is represented by reviewed dictionaries; no LLM, HTTP API,
file upload server, or production/demo SQLite database is involved.
"""

import unittest
from datetime import date
from unittest.mock import patch

from sqlalchemy import create_engine, event, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

# Import the models package to register every table with Base.metadata.
from backend.models import Base
from backend.models.case import Case
from backend.models.task import Task
from backend.models.source import Source
from backend.models.event import Event
from backend.models.evidence import Evidence
from backend.models.resolution import Resolution

from backend.services.approval_service import apply_approved_case, apply_approved_tasks
from backend.services.case_service import update_case
from backend.services.task_service import update_task
from backend.services.workflow_service import (
    change_case_status,
    change_task_status,
    InvalidStateTransition,
)
from backend.services.evidence_service import record_field_update
from backend.services.resolution_service import (
    create_verified_resolution,
    verify_and_resolve_case,
)
from backend.services.case_detail_service import get_case_detail
from backend.services.operational_memory_service import find_similar_cases
from backend.services.errors import ConflictError, ServiceValidationError


class TestIntegrationServices(unittest.TestCase):
    """Each test receives its own schema and SQLite in-memory engine."""

    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(self.engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(
            bind=self.engine, autoflush=False, expire_on_commit=False
        )
        self.db = self.Session()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(self.engine)
        self.engine.dispose()

    def _count(self, model, db=None):
        session = db if db is not None else self.db
        return session.execute(select(func.count()).select_from(model)).scalar_one()

    def _approve_case(self, *, tasks=None, title="Lỗi đóng gói lô PKG-104"):
        if tasks is None:
            tasks = [
                {"title": "Kiểm tra máy đóng gói A", "assignee": "Lan",
                 "due_date": date(2026, 11, 27)},
                {"title": "Kiểm định 10 sản phẩm lỗi", "assignee": "Huy"},
            ]
        return apply_approved_case(
            self.db,
            reviewed_case={
                "title": title,
                "description": "Khách phản ánh lô PKG-104 có sản phẩm lỗi đóng gói",
                "category": "QUALITY_ISSUE",
                "priority": "HIGH",
            },
            reviewed_tasks=tasks,
            source_type="COMPLAINT",
            source_content="Lô PKG-104 bị lỗi, đề nghị xử lý trước thứ Sáu.",
            actor="CSKH",
        )

    def _start_case(self, *, tasks=None):
        approved = self._approve_case(tasks=tasks)
        case_id = approved["case"].id
        change_case_status(
            self.db, case_id=case_id,
            target_status="IN_PROGRESS", actor="Quan ly",
        )
        return approved

    def _complete_tasks(self, tasks):
        for task in tasks:
            change_task_status(
                self.db, task_id=task.id,
                target_status="IN_PROGRESS", actor=task.assignee or "Ky thuat",
            )
            change_task_status(
                self.db, task_id=task.id,
                target_status="DONE", actor=task.assignee or "Ky thuat",
            )

    def _ready_for_resolution(self):
        approved = self._start_case()
        case_id = approved["case"].id
        self._complete_tasks(approved["tasks"])
        recorded = record_field_update(
            self.db,
            case_id=case_id,
            task_id=approved["tasks"][0].id,
            uploaded_by="Lan",
            note="Đã thay màng và chạy thử 20 sản phẩm",
            file_path="evidence/pkg-104-test.jpg",
        )
        change_case_status(
            self.db, case_id=case_id,
            target_status="PENDING_VERIFICATION", actor="Quan ly",
        )
        return approved, recorded

    def test_01_full_lifecycle_case_tasks_evidence_resolution_close_and_memory(self):
        """One case ID follows the complete business process, with an audit trail."""
        approved = self._approve_case()
        case_id = approved["case"].id
        self.assertEqual(approved["case"].status, "OPEN")
        self.assertTrue(all(t.case_id == case_id for t in approved["tasks"]))
        self.assertEqual(approved["source"].case_id, case_id)

        meeting = apply_approved_tasks(
            self.db,
            case_id=case_id,
            reviewed_tasks=[{"title": "Kiểm tra lại nhiệt độ máy", "assignee": "Lan"}],
            source_type="MEETING",
            source_content="Lan kiểm tra lại nhiệt độ máy A.",
            actor="Quan ly",
        )
        self.assertEqual(meeting["source"].case_id, case_id)
        all_tasks = approved["tasks"] + meeting["tasks"]

        change_case_status(self.db, case_id=case_id,
                           target_status="IN_PROGRESS", actor="Quan ly")
        self._complete_tasks(all_tasks)
        field_update = record_field_update(
            self.db, case_id=case_id, task_id=approved["tasks"][0].id,
            uploaded_by="Lan", note="Máy đã chạy thử đạt yêu cầu",
            file_path="evidence/pkg-104.jpg",
        )
        change_case_status(self.db, case_id=case_id,
                           target_status="PENDING_VERIFICATION", actor="Quan ly")
        resolved = verify_and_resolve_case(
            self.db, case_id=case_id,
            summary="Đã thay màng và kiểm định sản phẩm đạt yêu cầu",
            actor="Huy",
            customer_reply_draft="Kính gửi khách hàng, lô hàng đã được kiểm tra.",
        )
        self.assertEqual(resolved["case"].status, "RESOLVED")
        self.assertEqual(resolved["resolution"].case_id, case_id)
        change_case_status(
            self.db, case_id=case_id, target_status="CLOSED",
            actor="CSKH", closure_confirmed=True,
        )
        self.db.commit()

        # Verify persistence using a new Session after commit.
        with self.Session() as reader:
            detail = get_case_detail(reader, case_id=case_id)
            self.assertEqual(detail["case"].status, "CLOSED")
            self.assertEqual(len(detail["tasks"]), 3)
            self.assertTrue(all(t.status == "DONE" for t in detail["tasks"]))
            self.assertEqual(len(detail["sources"]), 2)
            self.assertEqual(len(detail["evidence"]), 1)
            self.assertEqual(detail["evidence"][0].id, field_update["evidence"].id)
            self.assertEqual(detail["resolution"].verified_by, "Huy")
            self.assertEqual(
                sum(e.action == "CASE_RESOLVED" for e in detail["events"]), 1
            )
            self.assertEqual(
                sum(e.action == "CASE_CLOSED" for e in detail["events"]), 1
            )
            self.assertEqual(
                sum(e.action == "EVIDENCE_ADDED" for e in detail["events"]), 1
            )
            self.assertEqual(
                sum(e.action == "TASK_CREATED" for e in detail["events"]), 3
            )
            matches = find_similar_cases(reader, query="lỗi đóng gói thay màng")
            self.assertTrue(any(m["case_id"] == case_id for m in matches))

    def test_02_unapproved_or_invalid_proposal_does_not_write(self):
        """A proposal alone is not persisted; validation failure stays atomic."""
        raw_proposal = {"title": "AI suggested issue", "description": "Not approved"}
        self.assertTrue(raw_proposal)  # The AI proposal is just local data.
        self.assertEqual(self._count(Case), 0)
        with self.assertRaises(ServiceValidationError):
            apply_approved_case(
                self.db,
                reviewed_case={"title": "", "description": "Missing valid title"},
                reviewed_tasks=[], source_type="COMPLAINT",
                source_content="A customer complaint", actor="CSKH",
            )
        self.db.rollback()
        self.assertEqual(self._count(Case), 0)
        self.assertEqual(self._count(Event), 0)

    def test_03_approved_batch_failure_rolls_back_case_source_tasks_events(self):
        with self.assertRaisesRegex(ServiceValidationError, "title"):
            self._approve_case(tasks=[
                {"title": "First valid task", "assignee": "Lan"},
                {"title": "   ", "assignee": "Huy"},
            ])
        self.db.rollback()
        with self.Session() as reader:
            for model in (Case, Task, Source, Event):
                self.assertEqual(self._count(model, reader), 0, model.__name__)

    def test_04_failed_approved_tasks_batch_preserves_committed_baseline(self):
        approved = self._approve_case(tasks=[{"title": "Original task"}])
        case_id = approved["case"].id
        self.db.commit()
        with self.assertRaises(ServiceValidationError):
            apply_approved_tasks(
                self.db, case_id=case_id,
                reviewed_tasks=[{"title": "Valid"}, {"title": ""}],
                source_type="MEETING", source_content="Minutes", actor="Manager",
            )
        self.db.rollback()
        with self.Session() as reader:
            detail = get_case_detail(reader, case_id=case_id)
            self.assertEqual(len(detail["tasks"]), 1)
            self.assertEqual(len(detail["sources"]), 1)
            self.assertEqual(len(detail["events"]), 3)  # CASE + SOURCE + TASK

    def test_05_requires_task_before_case_in_progress(self):
        approved = self._approve_case(tasks=[])
        case_id = approved["case"].id
        before = self._count(Event)
        with self.assertRaises(ServiceValidationError):
            change_case_status(
                self.db, case_id=case_id,
                target_status="IN_PROGRESS", actor="Manager",
            )
        self.assertEqual(self.db.get(Case, case_id).status, "OPEN")
        self.assertEqual(self._count(Event), before)

    def test_06_invalid_or_duplicate_state_changes_create_no_events(self):
        approved = self._start_case()
        case_id = approved["case"].id
        task_id = approved["tasks"][0].id
        before = self._count(Event)
        with self.assertRaises(InvalidStateTransition):
            change_case_status(self.db, case_id=case_id,
                               target_status="CLOSED", actor="Manager",
                               closure_confirmed=True)
        with self.assertRaises(InvalidStateTransition):
            change_case_status(self.db, case_id=case_id,
                               target_status="IN_PROGRESS", actor="Manager")
        with self.assertRaises(InvalidStateTransition):
            change_task_status(self.db, task_id=task_id,
                               target_status="DONE", actor="Lan")
        self.assertEqual(self._count(Event), before)

    def test_07_pending_verification_requires_all_tasks_done(self):
        approved = self._start_case()
        case_id = approved["case"].id
        before = self._count(Event)
        self._complete_tasks(approved["tasks"][:1])
        after_task_events = self._count(Event)
        self.assertEqual(after_task_events - before, 2)
        with self.assertRaises(ServiceValidationError):
            change_case_status(self.db, case_id=case_id,
                               target_status="PENDING_VERIFICATION", actor="Manager")
        self.assertEqual(self.db.get(Case, case_id).status, "IN_PROGRESS")
        self.assertEqual(self._count(Event), after_task_events)

    def test_08_evidence_must_reference_task_in_same_case(self):
        one = self._start_case()
        two = self._start_case()
        one_case_id = one["case"].id
        other_task_id = two["tasks"][0].id
        before_events = self._count(Event)
        with self.assertRaises(ServiceValidationError):
            record_field_update(
                self.db, case_id=one_case_id, task_id=other_task_id,
                uploaded_by="Lan", note="Evidence cross-case should fail",
            )
        self.assertEqual(self._count(Evidence), 0)
        self.assertEqual(self._count(Event), before_events)

    def test_09_evidence_and_event_are_rolled_back_together(self):
        approved = self._start_case()
        case_id = approved["case"].id
        self.db.commit()
        try:
            record_field_update(
                self.db, case_id=case_id, task_id=approved["tasks"][0].id,
                uploaded_by="Lan", note="Temporary field update",
            )
            raise RuntimeError("Simulated failure before commit")
        except RuntimeError:
            self.db.rollback()
        with self.Session() as reader:
            self.assertEqual(self._count(Evidence, reader), 0)
            event_actions = [e.action for e in get_case_detail(reader, case_id=case_id)["events"]]
            self.assertNotIn("EVIDENCE_ADDED", event_actions)

    def test_10_cannot_resolve_without_evidence(self):
        approved = self._start_case()
        self._complete_tasks(approved["tasks"])
        case_id = approved["case"].id
        change_case_status(self.db, case_id=case_id,
                           target_status="PENDING_VERIFICATION", actor="Manager")
        before = self._count(Event)
        with self.assertRaises(ConflictError):
            verify_and_resolve_case(
                self.db, case_id=case_id,
                summary="Resolution without evidence", actor="Huy",
            )
        self.assertEqual(self._count(Resolution), 0)
        self.assertEqual(self.db.get(Case, case_id).status, "PENDING_VERIFICATION")
        self.assertEqual(self._count(Event), before)

    def test_11_resolution_and_state_transition_rollback_together(self):
        approved, _ = self._ready_for_resolution()
        case_id = approved["case"].id
        self.db.commit()
        # Inject a failure AFTER create_verified_resolution() flushes its row.
        with patch(
            "backend.services.resolution_service.change_case_status",
            side_effect=RuntimeError("Simulated downstream state failure"),
        ):
            with self.assertRaises(RuntimeError):
                verify_and_resolve_case(
                    self.db, case_id=case_id,
                    summary="Work completed", actor="Huy",
                )
        self.db.rollback()
        with self.Session() as reader:
            self.assertEqual(self._count(Resolution, reader), 0)
            detail = get_case_detail(reader, case_id=case_id)
            self.assertEqual(detail["case"].status, "PENDING_VERIFICATION")
            self.assertFalse(any(e.action == "CASE_RESOLVED" for e in detail["events"]))

    def test_12_close_requires_confirmation_without_creating_event(self):
        approved, _ = self._ready_for_resolution()
        case_id = approved["case"].id
        verify_and_resolve_case(self.db, case_id=case_id,
                                summary="Máy hoạt động bình thường", actor="Huy")
        before = self._count(Event)
        with self.assertRaises(ServiceValidationError):
            change_case_status(self.db, case_id=case_id,
                               target_status="CLOSED", actor="CSKH")
        self.assertEqual(self.db.get(Case, case_id).status, "RESOLVED")
        self.assertEqual(self._count(Event), before)

    def test_13_only_one_resolution_per_case(self):
        approved, _ = self._ready_for_resolution()
        case_id = approved["case"].id
        verify_and_resolve_case(self.db, case_id=case_id,
                                summary="Đã xử lý", actor="Huy")
        with self.assertRaises(ConflictError):
            create_verified_resolution(self.db, case_id=case_id,
                                       summary="Duplicate", actor="Huy")
        self.assertEqual(self._count(Resolution), 1)

    def test_14_database_enforces_foreign_key_for_orphan_task(self):
        self.db.add(Task(id="TASK-ORPHAN", case_id="CASE-NOT-EXIST",
                         title="Orphan task", status="TODO"))
        with self.assertRaises(IntegrityError):
            self.db.flush()
        self.db.rollback()
        self.assertEqual(self._count(Task), 0)

    def test_15_generic_crud_must_not_bypass_workflow(self):
        approved = self._approve_case()
        case_id = approved["case"].id
        task_id = approved["tasks"][0].id
        before = self._count(Event)
        with self.assertRaises(ServiceValidationError):
            update_case(self.db, case_id, changes={"status": "CLOSED"})
        with self.assertRaises(ServiceValidationError):
            update_task(self.db, task_id, changes={"status": "DONE"})
        self.assertEqual(self.db.get(Case, case_id).status, "OPEN")
        self.assertEqual(self.db.get(Task, task_id).status, "TODO")
        self.assertEqual(self._count(Event), before)


if __name__ == "__main__":
    unittest.main()
