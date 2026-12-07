import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import database


class FeedFreshnessTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db_path = self.root / "jobs.sqlite3"
        self.patches = [
            patch.object(database, "DB_PATH", self.db_path),
            patch.object(database, "DATA_DIR", self.root),
            patch.object(database, "PUBLIC_DEMO_MODE", False),
            patch.object(database, "RESUME_DIR", self.root / "resumes"),
        ]
        for item in self.patches:
            item.start()
        database.init_db()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_import_records_feed_observation_separately_from_posting_dates(self):
        job = {"source": "Test Feed", "source_id": "one", "title": "Data Analyst", "company": "Example", "posted_at": "2026-12-01"}
        database.import_live_jobs([job])
        first = database.list_jobs(include_demo=False)[0]
        self.assertTrue(first["last_seen_at"])
        self.assertEqual(first["posted_at"], "2026-12-01")
        self.assertEqual(first["last_updated_at"], "")

        database.import_live_jobs([job])
        second = database.list_jobs(include_demo=False)[0]
        self.assertGreaterEqual(second["last_seen_at"], first["last_seen_at"])
        self.assertEqual(second["posted_at"], "2026-12-01")

    def test_init_migrates_existing_jobs_table_without_changing_rows(self):
        with database.connection() as db:
            db.execute("DROP TABLE saved_jobs")
            db.execute("DROP TABLE applications")
            db.execute("DROP TABLE jobs")
            db.execute("""CREATE TABLE jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, source_id TEXT NOT NULL,
                title TEXT NOT NULL, company TEXT NOT NULL, location TEXT NOT NULL DEFAULT '',
                work_mode TEXT NOT NULL DEFAULT 'Not specified', employment_type TEXT NOT NULL DEFAULT 'Not specified',
                experience TEXT NOT NULL DEFAULT '', salary TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
                skills TEXT NOT NULL DEFAULT '[]', url TEXT NOT NULL DEFAULT '', is_demo INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL, posted_at TEXT NOT NULL DEFAULT '', last_updated_at TEXT NOT NULL DEFAULT '',
                UNIQUE(source, source_id))""")
            db.execute("INSERT INTO jobs (source,source_id,title,company,created_at,posted_at,last_updated_at) VALUES (?,?,?,?,?,?,?)",
                       ("Legacy", "old", "Analyst", "Example", "2026-01-01", "2025-12-31", ""))
        database.init_db()
        row = database.list_jobs(include_demo=False)[0]
        self.assertEqual(row["title"], "Analyst")
        self.assertEqual(row["posted_at"], "2025-12-31")
        self.assertEqual(row["last_seen_at"], "")


if __name__ == "__main__":
    unittest.main()
