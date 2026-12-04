"""Create a separate demo database containing only fictional sample listings."""
from __future__ import annotations

import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import database
from config import ROOT_DIR


def create_demo_database(path: Path | None = None) -> Path:
    target = Path(path or ROOT_DIR / "demo_data" / "jobhunter_public_demo.db").expanduser().resolve()
    if target.exists():
        raise FileExistsError(f"Refusing to replace existing demo database: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="jobhunter_demo_", dir=target.parent) as staging_dir:
        staged_db = Path(staging_dir) / "seed.sqlite3"
        old_values = (database.DB_PATH, database.DATA_DIR, database.PUBLIC_DEMO_MODE)
        try:
            database.PUBLIC_DEMO_MODE = False
            database.DB_PATH = staged_db
            database.DATA_DIR = staged_db.parent
            database.init_db()
            database.seed_demo_jobs()
            database.seed_demo_profile()
            database.PUBLIC_DEMO_MODE = True
            database.validate_public_demo_database()
        finally:
            database.DB_PATH, database.DATA_DIR, database.PUBLIC_DEMO_MODE = old_values
        staged_db.replace(target)
    return target


if __name__ == "__main__":
    result = create_demo_database()
    print(f"Created isolated demo database: {result}")
    print(f"Fictional sample jobs: {len(database.DEMO_JOBS)}")
    print("One fictional sample profile; saved jobs, applications, resume uploads, and resume details: empty")
