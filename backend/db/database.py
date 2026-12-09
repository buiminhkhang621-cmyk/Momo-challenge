"""SQLAlchemy SQLite engine and FastAPI database dependency.

DATABASE_PATH can point to a persistent Railway volume (e.g. /data/flowops.db).
Do not use ephemeral container storage for production Case/Task data.
"""

from pathlib import Path
from typing import Generator

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from backend.config import settings
from backend.models import Base

ROOT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "flowops.db"

configured_path = settings.database_path.strip()
DB_PATH = Path(configured_path).expanduser() if configured_path else DEFAULT_DB_PATH
if not DB_PATH.is_absolute():
    DB_PATH = ROOT_DIR / DB_PATH
DB_PATH = DB_PATH.resolve()
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
    pool_pre_ping=True,
    echo=False,
)


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    """Enforce foreign keys and wait briefly for concurrent SQLite writers."""
    # Tests may create additional SQLite engines; these PRAGMAs are safe there.
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=10000")
    finally:
        cursor.close()


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
    expire_on_commit=False,
)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
