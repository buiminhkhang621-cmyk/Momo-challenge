import unittest
from datetime import date
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.models import Base, Case, Task
from backend.services.followup_service import get_attention_items


class TestFollowupService(unittest.TestCase):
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

    def test_attention_overdue_and_due_soon(self):
        as_of = date(2026, 11, 25)
        case = Case(id="CASE-F1", title="Case Active", description="Desc", status="IN_PROGRESS")
        self.db.add(case)
        self.db.flush()

        # Task 1: Overdue (due yesterday)
        t1 = Task(id="TASK-1", case_id=case.id, title="Overdue Task", assignee="Lan", due_date=date(2026, 11, 24), status="IN_PROGRESS")
        # Task 2: Due today (0 days left -> DUE_SOON)
        t2 = Task(id="TASK-2", case_id=case.id, title="Due Today Task", assignee="Minh", due_date=date(2026, 11, 25), status="TODO")
        # Task 3: Due in 2 days (2 days left -> DUE_SOON)
        t3 = Task(id="TASK-3", case_id=case.id, title="Due in 2 Days", assignee="Huy", due_date=date(2026, 11, 27), status="TODO")
        # Task 4: Due in 5 days (not due soon if days_ahead=2, has assignee, no flags)
        t4 = Task(id="TASK-4", case_id=case.id, title="Far Due Task", assignee="Huy", due_date=date(2026, 11, 30), status="TODO")
        # Task 5: Done task (should be excluded)
        t5 = Task(id="TASK-5", case_id=case.id, title="Done Task", assignee="Lan", due_date=date(2026, 11, 20), status="DONE")

        self.db.add_all([t1, t2, t3, t4, t5])
        self.db.commit()

        result = get_attention_items(self.db, as_of=as_of, days_ahead=2)
        summary = result["summary"]
        self.assertEqual(summary["overdue"], 1)
        self.assertEqual(summary["due_soon"], 2)
        self.assertEqual(result["total"], 3)

        # Check order: OVERDUE (CRITICAL) must be first
        items = result["items"]
        self.assertEqual(items[0]["task_id"], "TASK-1")
        self.assertEqual(items[0]["severity"], "CRITICAL")
        self.assertIn("OVERDUE", items[0]["flags"])

    def test_multiple_flags_single_card(self):
        as_of = date(2026, 11, 25)
        case = Case(id="CASE-F2", title="Case 2", description="Desc", status="OPEN")
        self.db.add(case)
        self.db.flush()

        # Task with missing assignee AND overdue
        t = Task(id="TASK-MULTI", case_id=case.id, title="Multi flag", assignee=None, due_date=date(2026, 11, 20), status="TODO")
        self.db.add(t)
        self.db.commit()

        result = get_attention_items(self.db, as_of=as_of, days_ahead=2)
        self.assertEqual(result["total"], 1)
        card = result["items"][0]
        self.assertIn("OVERDUE", card["flags"])
        self.assertIn("MISSING_ASSIGNEE", card["flags"])
        self.assertEqual(card["severity"], "CRITICAL")
        self.assertEqual(result["summary"]["overdue"], 1)
        self.assertEqual(result["summary"]["missing_assignee"], 1)

    def test_closed_case_tasks_excluded(self):
        as_of = date(2026, 11, 25)
        case_closed = Case(id="CASE-CLOSED", title="Closed Case", description="Desc", status="CLOSED")
        self.db.add(case_closed)
        self.db.flush()

        t = Task(id="TASK-CLOSED", case_id=case_closed.id, title="Task in closed case", assignee="Lan", due_date=date(2026, 11, 20), status="TODO")
        self.db.add(t)
        self.db.commit()

        result = get_attention_items(self.db, as_of=as_of, days_ahead=2)
        self.assertEqual(result["total"], 0)


if __name__ == "__main__":
    unittest.main()
