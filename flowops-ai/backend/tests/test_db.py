"""
Database tests for FlowOps AI.

Run with: python -m unittest backend.tests.test_db -v
"""

import unittest
from datetime import date, datetime, timezone
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from backend.models import Base, Case, Task, Resolution


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TestDatabase(unittest.TestCase):
    """Test database models and constraints."""
    
    @classmethod
    def setUpClass(cls):
        """Set up in-memory database for testing."""
        # Use in-memory SQLite for testing
        cls.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        
        # Enable foreign key constraints for SQLite
        from sqlalchemy import event
        @event.listens_for(cls.engine, "connect")
        def set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
        
        Base.metadata.create_all(cls.engine)
        cls.SessionLocal = sessionmaker(bind=cls.engine)
    
    @classmethod
    def tearDownClass(cls):
        """Clean up after tests."""
        cls.engine.dispose()
    
    def setUp(self):
        """Set up test data."""
        self.session = self.SessionLocal()
    
    def tearDown(self):
        """Clean up after each test."""
        self.session.rollback()
        self.session.close()
    
    def test_six_tables_and_join(self):
        """Test that all 6 tables exist and can join Case with Tasks."""
        # Check tables exist
        result = self.session.execute(text("SELECT name FROM sqlite_master WHERE type='table'"))
        tables = [row[0] for row in result]
        
        expected_tables = {'cases', 'tasks', 'sources', 'events', 'evidence', 'resolutions'}
        self.assertEqual(set(tables), expected_tables)
        
        # Create test case
        case = Case(
            id="TEST-001",
            title="Test Case",
            description="Test Description",
            category="TEST",
            priority="MEDIUM",
            status="OPEN",
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.session.add(case)
        
        # Create test task
        task = Task(
            id="TEST-TASK-001",
            case_id="TEST-001",
            title="Test Task",
            status="TODO",
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.session.add(task)
        self.session.commit()
        
        # Query with join
        tasks = self.session.query(Task).filter(Task.case_id == "TEST-001").all()
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].id, "TEST-TASK-001")
    
    def test_foreign_key_rejects_orphan_task(self):
        """Test that foreign key constraint rejects orphan tasks."""
        # Try to create task with non-existent case
        task = Task(
            id="ORPHAN-001",
            case_id="NONEXISTENT",
            title="Orphan Task",
            status="TODO",
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.session.add(task)
        
        # Should raise IntegrityError due to FK constraint
        with self.assertRaises(Exception):
            self.session.commit()
    
    def test_only_one_resolution_per_case(self):
        """Test that UNIQUE constraint on resolutions.case_id is enforced."""
        # Create test case
        case = Case(
            id="TEST-RES-001",
            title="Test Resolution Case",
            description="Test",
            category="TEST",
            priority="MEDIUM",
            status="RESOLVED",
            created_at=utc_now(),
            updated_at=utc_now()
        )
        self.session.add(case)
        
        # Create first resolution
        res1 = Resolution(
            id="RES-001",
            case_id="TEST-RES-001",
            summary="First resolution",
            verified_by="user1",
            verified_at=utc_now()
        )
        self.session.add(res1)
        self.session.commit()
        
        # Try to create second resolution for same case
        res2 = Resolution(
            id="RES-002",
            case_id="TEST-RES-001",
            summary="Second resolution",
            verified_by="user2",
            verified_at=utc_now()
        )
        self.session.add(res2)
        
        # Should raise IntegrityError due to UNIQUE constraint
        with self.assertRaises(Exception):
            self.session.commit()


if __name__ == "__main__":
    unittest.main()