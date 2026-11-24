"""
Database configuration for FlowOps AI.

This module sets up SQLAlchemy engine, session factory, and provides
the get_db() dependency for FastAPI.
"""

from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, Session
from typing import Generator

# Import Base from models
from backend.models import Base

# Database path: backend/data/flowops.db
DB_PATH = Path(__file__).resolve().parent.parent / "data" / "flowops.db"

# Ensure data directory exists
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

# Database URL
SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

# Create engine
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},  # Needed for SQLite
    echo=False  # Set to True for SQL debugging
)


# Enable foreign key constraints for SQLite
@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    """Enable foreign key constraints for SQLite connections."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


# Session factory
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False
)


def get_db() -> Generator[Session, None, None]:
    """
    Dependency function that yields a database session.
    
    Use with FastAPI's Depends(get_db) for automatic session management.
    The session is automatically closed when the request ends.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()