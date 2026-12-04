import sqlite3
import tempfile
from contextlib import closing
import unittest
from pathlib import Path

from unittest.mock import patch

import database
from create_demo_database import create_demo_database


class DemoDatabaseTests(unittest.TestCase):
    def test_creates_only_fictional_jobs_and_no_personal_records(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = create_demo_database(Path(temp_dir) / "demo.sqlite3")
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 4)
                self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs WHERE is_demo != 1").fetchone()[0], 0)
                self.assertEqual(db.execute("SELECT full_name,email,resume_text FROM profile").fetchone(), ("Sample Candidate (Fictional)", "", ""))
                for table in ("saved_jobs", "applications", "resume_uploads", "resume_profile_details", "settings"):
                    self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)

    def test_public_demo_database_connection_cannot_write(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = create_demo_database(Path(temp_dir) / "readonly.sqlite3")
            with patch.object(database, "DB_PATH", path), patch.object(database, "PUBLIC_DEMO_MODE", True):
                with self.assertRaises(sqlite3.OperationalError):
                    with database.connection() as db:
                        db.execute("DELETE FROM jobs")
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 4)

    def test_dedicated_public_database_cannot_be_written_when_demo_flag_is_missing(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = create_demo_database(Path(temp_dir) / "jobhunter_public_demo.db")
            with patch.object(database, "DB_PATH", path), patch.object(database, "PUBLIC_DEMO_MODE", False):
                with self.assertRaises(sqlite3.OperationalError):
                    with database.connection() as db:
                        db.execute("DELETE FROM jobs")
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 4)

    def test_public_demo_resume_upload_is_blocked_before_file_creation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            resume_dir = Path(temp_dir) / "uploads"
            with patch.object(database, "PUBLIC_DEMO_MODE", True), patch.object(database, "RESUME_DIR", resume_dir):
                with self.assertRaises(PermissionError):
                    database.store_resume_upload("sample.pdf", b"not a real resume", "application/pdf")
            self.assertFalse(resume_dir.exists())

    def test_refuses_to_overwrite_an_existing_database(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "existing.sqlite3"
            path.write_bytes(b"keep me")
            with self.assertRaises(FileExistsError):
                create_demo_database(path)
            self.assertEqual(path.read_bytes(), b"keep me")


if __name__ == "__main__":
    unittest.main()
