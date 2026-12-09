import unittest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.models import Base, Case, Task, Source, Event
from backend.services.approval_service import apply_approved_case, apply_approved_tasks
from backend.services.traceability_service import get_task_source_refs
from backend.services.errors import NotFoundError


class TestTraceabilityService(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        Session = sessionmaker(bind=self.engine)
        self.db = Session()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=self.engine)

    def test_traceability_verified_excerpt(self):
        transcript = "Cuộc họp sáng: Lan kiểm tra máy đóng gói A trước thứ Sáu tới nhé."
        reviewed_case = {
            "title": "Máy đóng gói A gặp lỗi",
            "description": "Lỗi nhiệt dán màng",
            "category": "EQUIPMENT_ISSUE",
        }
        reviewed_tasks = [
            {
                "title": "Kiểm tra máy đóng gói A",
                "assignee": "Lan",
                "due_date": date(2026, 11, 28),
                "source_excerpt": "Lan kiểm tra máy đóng gói A trước thứ Sáu",
            }
        ]

        result = apply_approved_case(
            self.db,
            reviewed_case=reviewed_case,
            reviewed_tasks=reviewed_tasks,
            source_type="MEETING",
            source_content=transcript,
            actor="manager@flowops.ai",
        )
        self.db.commit()

        task = result["tasks"][0]
        source = result["source"]

        trace = get_task_source_refs(self.db, task_id=task.id)
        self.assertEqual(trace["traceability_status"], "VERIFIED_EXCERPT")
        self.assertEqual(len(trace["sources"]), 1)
        self.assertEqual(trace["sources"][0]["source_id"], source.id)
        self.assertTrue(trace["sources"][0]["verified"])
        self.assertEqual(trace["sources"][0]["excerpt"], "Lan kiểm tra máy đóng gói A trước thứ Sáu")

    def test_traceability_unverified_fabricated_excerpt(self):
        transcript = "Cuộc họp sáng: Lan kiểm tra máy đóng gói A trước thứ Sáu tới nhé."
        reviewed_case = {
            "title": "Máy đóng gói A gặp lỗi",
            "description": "Lỗi nhiệt dán màng",
            "category": "EQUIPMENT_ISSUE",
        }
        reviewed_tasks = [
            {
                "title": "Kiểm tra máy đóng gói A",
                "assignee": "Lan",
                "due_date": date(2026, 11, 28),
                "source_excerpt": "Huy thay linh kiện máy B ngay lập tức",  # Fabricated, not in transcript
            }
        ]

        result = apply_approved_case(
            self.db,
            reviewed_case=reviewed_case,
            reviewed_tasks=reviewed_tasks,
            source_type="MEETING",
            source_content=transcript,
            actor="manager@flowops.ai",
        )
        self.db.commit()

        task = result["tasks"][0]
        trace = get_task_source_refs(self.db, task_id=task.id)
        self.assertEqual(trace["traceability_status"], "CASE_LEVEL_ONLY")
        self.assertEqual(len(trace["sources"]), 1)
        self.assertFalse(trace["sources"][0]["verified"])

    def test_manual_task_no_source_link(self):
        case = Case(
            id="CASE-MANUAL-1",
            title="Manual Case",
            description="No source transcript",
        )
        self.db.add(case)
        self.db.flush()

        task = Task(
            id="TASK-M1",
            case_id=case.id,
            title="Manual Task",
            assignee="Huy",
        )
        self.db.add(task)
        self.db.commit()

        trace = get_task_source_refs(self.db, task_id=task.id)
        self.assertEqual(trace["traceability_status"], "NO_SOURCE_LINK")
        self.assertEqual(len(trace["sources"]), 0)

    def test_traceability_task_not_found(self):
        with self.assertRaises(NotFoundError):
            get_task_source_refs(self.db, task_id="NON-EXISTENT")


if __name__ == "__main__":
    unittest.main()
