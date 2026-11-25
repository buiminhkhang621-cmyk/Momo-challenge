import unittest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.models import Base, Case, Task, Source
from backend.services.readiness_service import evaluate_proposal_readiness, evaluate_case_readiness
from backend.services.errors import NotFoundError


class TestReadinessService(unittest.TestCase):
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

    def test_proposal_missing_assignee_and_due_date(self):
        proposal_case = {
            "title": "Sự cố máy dán nhãn",
            "description": "Máy dán nhãn bị kẹt keo",
            "category": "EQUIPMENT_ISSUE",
        }
        proposal_tasks = [
            {"title": "Kiểm tra thanh nhiệt", "assignee": None, "due_date": None}
        ]
        result = evaluate_proposal_readiness(
            proposed_case=proposal_case,
            proposed_tasks=proposal_tasks,
            raw_text="Kiểm tra thanh nhiệt sớm trước khi chạy tiếp.",
        )
        self.assertEqual(result["readiness_status"], "NEEDS_CLARIFICATION")
        self.assertIn("assignee", result["missing_fields"])
        self.assertIn("due_date", result["missing_fields"])
        self.assertIn("machine_id", result["missing_fields"])

        flags = result["task_checks"][0]["flags"]
        flag_codes = [f["code"] for f in flags]
        self.assertIn("MISSING_ASSIGNEE", flag_codes)
        self.assertIn("MISSING_DUE_DATE", flag_codes)
        self.assertIn("AMBIGUOUS_DUE_DATE", flag_codes)

    def test_proposal_ready_when_complete(self):
        proposal_case = {
            "title": "Kiểm tra định kỳ máy M-01",
            "description": "Bảo dưỡng máy M-01 định kỳ",
            "category": "EQUIPMENT_ISSUE",
        }
        proposal_tasks = [
            {
                "title": "Thay dầu máy M-01",
                "assignee": "Nguyen Van A",
                "due_date": date(2026, 12, 1),
            }
        ]
        result = evaluate_proposal_readiness(
            proposed_case=proposal_case,
            proposed_tasks=proposal_tasks,
            raw_text="Nguyen Van A thay dầu máy M-01 vào 2026-12-01.",
        )
        self.assertEqual(result["readiness_status"], "READY")
        self.assertEqual(len(result["missing_fields"]), 0)

    def test_case_readiness_done_task_not_penalized(self):
        case = Case(
            id="CASE-READINESS-1",
            title="Sự cố chung",
            description="Mô tả sự cố chung",
            category="GENERAL",
            status="IN_PROGRESS",
        )
        self.db.add(case)
        self.db.flush()

        task_done = Task(
            id="TASK-D1",
            case_id=case.id,
            title="Đã làm xong",
            assignee="Lan",
            due_date=None,
            status="DONE",
        )
        self.db.add(task_done)
        self.db.commit()

        res = evaluate_case_readiness(self.db, case_id=case.id)
        self.assertEqual(res["readiness_status"], "READY")
        self.assertEqual(res["task_checks"][0]["status"], "NOT_APPLICABLE")

    def test_case_readiness_not_found(self):
        with self.assertRaises(NotFoundError):
            evaluate_case_readiness(self.db, case_id="NON-EXISTENT")


if __name__ == "__main__":
    unittest.main()
