"""
Database initialization and seeding for FlowOps AI.

Run this module to create tables and seed demo data:
    python -m backend.db.init_db
"""

from datetime import datetime, timezone, date
from backend.db.database import engine, SessionLocal
from backend.models import Base, Case, Task, Source, Event, Evidence, Resolution


def utc_now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


def init_database() -> None:
    """Create all database tables."""
    Base.metadata.create_all(bind=engine)
    print("Database tables created successfully.")


def seed_demo() -> None:
    """Seed demo data if not exists."""
    with SessionLocal.begin() as session:
        # Check if demo case already exists
        existing_case = session.get(Case, "CASE-104")
        if existing_case:
            print("Demo data already exists. Skipping seed.")
            return
        
        # Create demo case
        demo_case = Case(
            id="CASE-104",
            title="Lỗi đóng gói lô PKG-104",
            description="Khách báo có 10 sản phẩm đóng gói lỗi; cần kiểm tra nguyên nhân.",
            category="QUALITY_ISSUE",
            priority="HIGH",
            status="OPEN",
            created_at=utc_now(),
            updated_at=utc_now()
        )
        session.add(demo_case)
        
        # Create demo source
        demo_source = Source(
            id="SRC-001",
            case_id="CASE-104",
            source_type="COMPLAINT",
            content="Lô PKG-104 có 10 sản phẩm lỗi đóng gói. Vui lòng kiểm tra và phản hồi trước 27/11.",
            created_at=utc_now()
        )
        session.add(demo_source)
        
        # Create demo tasks
        task1 = Task(
            id="TASK-001",
            case_id="CASE-104",
            title="Kiểm tra máy đóng gói A",
            description=None,
            assignee="Lan",
            due_date=date(2026, 11, 27),
            status="TODO",
            created_at=utc_now(),
            updated_at=utc_now()
        )
        session.add(task1)
        
        task2 = Task(
            id="TASK-002",
            case_id="CASE-104",
            title="Kiểm định 10 sản phẩm lỗi",
            description=None,
            assignee="Huy",
            due_date=date(2026, 11, 27),
            status="TODO",
            created_at=utc_now(),
            updated_at=utc_now()
        )
        session.add(task2)
        
        # Create demo event
        demo_event = Event(
            id="EVT-001",
            case_id="CASE-104",
            actor="demo_user",
            action="CASE_CREATED",
            details={"origin": "sample_data"},
            timestamp=utc_now()
        )
        session.add(demo_event)
        
        print("Demo data seeded successfully.")
        print("  - Case: CASE-104")
        print("  - Tasks: TASK-001, TASK-002")


def print_demo() -> None:
    """Print demo data to verify seeding."""
    with SessionLocal() as session:
        cases = session.query(Case).all()
        print("\n=== Demo Data ===")
        print(f"Total cases: {len(cases)}")
        
        for case in cases:
            print(f"\nCase: {case.id} - {case.title}")
            print(f"  Status: {case.status}")
            print(f"  Priority: {case.priority}")
            
            tasks = session.query(Task).filter(Task.case_id == case.id).all()
            print(f"  Tasks ({len(tasks)}):")
            for task in tasks:
                print(f"    - {task.id}: {task.title} (Assignee: {task.assignee})")
        
        print("\n=== Verification ===")
        assert len(cases) == 1, f"Expected 1 case, found {len(cases)}"
        assert len(tasks) == 2, f"Expected 2 tasks, found {len(tasks)}"
        print("✓ Database verification passed.")


def main() -> None:
    """Main entry point for database initialization."""
    print("Initializing FlowOps AI database...")
    init_database()
    seed_demo()
    print_demo()
    print("\nDatabase initialization complete.")


if __name__ == "__main__":
    main()