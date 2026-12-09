"""Idempotent cloud startup schema bootstrap.

Run before starting Uvicorn; unlike init_db.main(), this does not assert a
specific number of Cases and it never wipes existing production data.

Schema creation is suitable for this fixed-schema MVP. For future schema
changes use Alembic migrations rather than relying on create_all().
"""

import os
from backend.db.database import engine, DB_PATH
from backend.models import Base


def main() -> None:
    Base.metadata.create_all(bind=engine)
    print(f"FlowOps database schema ready: {DB_PATH}", flush=True)
    if os.getenv("SEED_DEMO_DATA", "false").strip().lower() in {"true", "1", "yes"}:
        from backend.db.init_db import seed_demo
        seed_demo()


if __name__ == "__main__":
    main()
