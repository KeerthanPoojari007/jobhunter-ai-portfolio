"""SQLite persistence for jobs, saved jobs, applications, profile, and settings."""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from config import DB_PATH, DATA_DIR, PUBLIC_DEMO_MODE, RESUME_DIR

DEMO_JOBS = [
    {"source": "Demo data", "source_id": "demo-001", "title": "Product Data Analyst", "company": "Northstar Labs (Demo)", "location": "Bengaluru, India", "work_mode": "Hybrid", "employment_type": "Full-time", "experience": "2–4 years", "salary": "₹12–18 LPA (illustrative)", "description": "Demo role for exploring analytics workflows, SQL, dashboards, and product experiments. This is fictional sample content and is not a live vacancy.", "skills": ["SQL", "Python", "Product Analytics", "Tableau"], "url": "", "is_demo": 1},
    {"source": "Demo data", "source_id": "demo-002", "title": "Python Backend Engineer", "company": "Fern & Finch (Demo)", "location": "Remote, India", "work_mode": "Remote", "employment_type": "Full-time", "experience": "3–6 years", "salary": "₹18–26 LPA (illustrative)", "description": "Demo role for exploring Python services, API design, and database-backed applications. This is fictional sample content and is not a live vacancy.", "skills": ["Python", "FastAPI", "PostgreSQL", "Docker"], "url": "", "is_demo": 1},
    {"source": "Demo data", "source_id": "demo-003", "title": "AI Product Operations Associate", "company": "Brightpath Studio (Demo)", "location": "Bengaluru, India", "work_mode": "Hybrid", "employment_type": "Full-time", "experience": "1–3 years", "salary": "₹9–14 LPA (illustrative)", "description": "Demo role for exploring AI product launches, research operations, and cross-functional planning. This is fictional sample content and is not a live vacancy.", "skills": ["Product Operations", "Research", "AI", "Communication"], "url": "", "is_demo": 1},
    {"source": "Demo data", "source_id": "demo-004", "title": "Frontend Developer", "company": "Canopy Digital (Demo)", "location": "Pune, India", "work_mode": "Remote", "employment_type": "Contract", "experience": "2–5 years", "salary": "₹10–16 LPA (illustrative)", "description": "Demo role for exploring accessible web interfaces and frontend engineering practices. This is fictional sample content and is not a live vacancy.", "skills": ["React", "TypeScript", "CSS", "Accessibility"], "url": "", "is_demo": 1},
]

DEMO_PROFILE = {
    "full_name": "Sample Candidate (Fictional)",
    "email": "",
    "target_roles": ["Product Data Analyst", "Data Analyst"],
    "skills": ["SQL", "Python", "Product Analytics", "Tableau"],
    "locations": ["Bengaluru"],
    "experience_level": "1–3 years",
    "resume_text": "",
}


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    if PUBLIC_DEMO_MODE or DB_PATH.name == "jobhunter_public_demo.db":
        if not DB_PATH.is_file():
            raise FileNotFoundError("The read-only demo database is missing.")
        uri = DB_PATH.resolve().as_uri() + "?mode=ro&immutable=1"
        conn = sqlite3.connect(uri, timeout=15, uri=True)
        conn.execute("PRAGMA query_only = ON")
    else:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, source_id TEXT NOT NULL,
            title TEXT NOT NULL, company TEXT NOT NULL, location TEXT NOT NULL DEFAULT '',
            work_mode TEXT NOT NULL DEFAULT 'Not specified', employment_type TEXT NOT NULL DEFAULT 'Not specified',
            experience TEXT NOT NULL DEFAULT '', salary TEXT NOT NULL DEFAULT '', description TEXT NOT NULL DEFAULT '',
            skills TEXT NOT NULL DEFAULT '[]', url TEXT NOT NULL DEFAULT '', is_demo INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL, posted_at TEXT NOT NULL DEFAULT '', last_updated_at TEXT NOT NULL DEFAULT '',
            last_seen_at TEXT NOT NULL DEFAULT '', UNIQUE(source, source_id)
        );
        CREATE TABLE IF NOT EXISTS saved_jobs (
            job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE, saved_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS applications (
            job_id INTEGER PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
            status TEXT NOT NULL DEFAULT 'Interested', applied_date TEXT, notes TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS profile (
            id INTEGER PRIMARY KEY CHECK(id=1), full_name TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '',
            target_roles TEXT NOT NULL DEFAULT '[]', skills TEXT NOT NULL DEFAULT '[]', locations TEXT NOT NULL DEFAULT '[]',
            experience_level TEXT NOT NULL DEFAULT '', resume_text TEXT NOT NULL DEFAULT '',
            field_sources TEXT NOT NULL DEFAULT '{}', updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY, value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS resume_uploads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            original_name TEXT NOT NULL,
            stored_name TEXT NOT NULL UNIQUE,
            relative_path TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            content_type TEXT NOT NULL,
            uploaded_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS resume_profile_details (
            id INTEGER PRIMARY KEY CHECK(id=1),
            details_json TEXT NOT NULL,
            field_sources_json TEXT NOT NULL,
            source_resume_upload_id INTEGER REFERENCES resume_uploads(id),
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_jobs_title ON jobs(title);
        CREATE INDEX IF NOT EXISTS idx_applications_status ON applications(status);
        """)
        profile_columns = {row["name"] for row in db.execute("PRAGMA table_info(profile)")}
        if "field_sources" not in profile_columns:
            db.execute("ALTER TABLE profile ADD COLUMN field_sources TEXT NOT NULL DEFAULT '{}' ")
        job_columns = {row["name"] for row in db.execute("PRAGMA table_info(jobs)")}
        if "posted_at" not in job_columns:
            db.execute("ALTER TABLE jobs ADD COLUMN posted_at TEXT NOT NULL DEFAULT ''")
        if "last_updated_at" not in job_columns:
            db.execute("ALTER TABLE jobs ADD COLUMN last_updated_at TEXT NOT NULL DEFAULT ''")
        if "last_seen_at" not in job_columns:
            db.execute("ALTER TABLE jobs ADD COLUMN last_seen_at TEXT NOT NULL DEFAULT ''")


def seed_demo_jobs() -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connection() as db:
        for job in DEMO_JOBS:
            db.execute("""INSERT OR IGNORE INTO jobs
                (source,source_id,title,company,location,work_mode,employment_type,experience,salary,description,skills,url,is_demo,created_at)
                VALUES (:source,:source_id,:title,:company,:location,:work_mode,:employment_type,:experience,:salary,:description,:skills,:url,:is_demo,:created_at)""",
                {**job, "skills": json.dumps(job["skills"]), "created_at": now})


def seed_demo_profile() -> None:
    """Add a clearly fictional profile to the isolated portfolio demo database."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    field_sources = {key: "fictional_demo" for key in (
        "full_name", "email", "target_roles", "skills", "locations", "experience_level", "resume_text"
    )}
    with connection() as db:
        db.execute("""INSERT INTO profile
            (id,full_name,email,target_roles,skills,locations,experience_level,resume_text,field_sources,updated_at)
            VALUES(1,?,?,?,?,?,?,?,?,?)""",
            (DEMO_PROFILE["full_name"], DEMO_PROFILE["email"], json.dumps(DEMO_PROFILE["target_roles"]),
             json.dumps(DEMO_PROFILE["skills"]), json.dumps(DEMO_PROFILE["locations"]),
             DEMO_PROFILE["experience_level"], DEMO_PROFILE["resume_text"], json.dumps(field_sources), now))


def validate_public_demo_database() -> None:
    """Reject any public-demo database that is not the expected fictional-only dataset."""
    with connection() as db:
        rows = db.execute("""SELECT source,source_id,title,company,location,work_mode,employment_type,
            experience,salary,description,skills,url,is_demo,posted_at,last_updated_at,last_seen_at FROM jobs""").fetchall()
        expected_jobs = {
            (job["source"], job["source_id"], job["title"], job["company"], job["location"],
             job["work_mode"], job["employment_type"], job["experience"], job["salary"],
             job["description"], json.dumps(job["skills"]), job["url"], 1, "", "", "")
            for job in DEMO_JOBS
        }
        if {tuple(row) for row in rows} != expected_jobs:
            raise ValueError("Public demo database must contain only the bundled fictional demo jobs with no listing dates or links.")
        table_names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if table_names != {"jobs", "saved_jobs", "applications", "profile", "settings", "resume_uploads", "resume_profile_details"}:
            raise ValueError("Public demo database contains an unexpected table.")
        profile = db.execute("SELECT * FROM profile").fetchall()
        if len(profile) != 1:
            raise ValueError("Public demo database must contain exactly one fictional sample profile.")
        values = dict(profile[0])
        for key in ("full_name", "email", "experience_level", "resume_text"):
            if values.get(key) != DEMO_PROFILE[key]:
                raise ValueError("Public demo profile did not match the approved fictional sample.")
        for key in ("target_roles", "skills", "locations"):
            if json.loads(values.get(key, "[]")) != DEMO_PROFILE[key]:
                raise ValueError("Public demo profile did not match the approved fictional sample.")
        expected_sources = {key: "fictional_demo" for key in (
            "full_name", "email", "target_roles", "skills", "locations", "experience_level", "resume_text"
        )}
        if json.loads(values.get("field_sources", "{}")) != expected_sources:
            raise ValueError("Public demo profile fields must be marked as fictional sample data.")
        for table in ("saved_jobs", "applications", "resume_uploads", "resume_profile_details", "settings"):
            if db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] != 0:
                raise ValueError(f"Public demo database must have no rows in {table}.")
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        if integrity != "ok":
            raise ValueError(f"Public demo database integrity check failed: {integrity}")


def list_jobs(*, query: str = "", location: str = "", work_mode: str = "All", employment_type: str = "All", include_demo: bool = True, saved_only: bool = False, status: str = "All", tracked_only: bool = False) -> list[dict[str, Any]]:
    clauses, args = [], []
    if query.strip():
        clauses.append("(j.title LIKE ? OR j.company LIKE ? OR j.description LIKE ? OR j.skills LIKE ?)")
        term = f"%{query.strip()}%"
        args.extend([term] * 4)
    if location.strip():
        location_key = location.strip().casefold()
        if location_key in {"bangalore", "bengaluru"}:
            clauses.append("(j.location LIKE ? OR j.location LIKE ? OR j.location LIKE '%PAN India%' OR (j.work_mode LIKE '%Remote%' AND (j.location LIKE '%India%' OR j.location LIKE '%APAC%' OR j.location LIKE '%Asia%' OR j.location LIKE '%Anywhere%' OR j.location LIKE '%Remote%'))) ")
            args.extend(["%Bangalore%", "%Bengaluru%"])
        else:
            clauses.append("j.location LIKE ?")
            args.append(f"%{location.strip()}%")
    if work_mode != "All": clauses.append("j.work_mode = ?"); args.append(work_mode)
    if employment_type != "All": clauses.append("j.employment_type = ?"); args.append(employment_type)
    if not include_demo: clauses.append("j.is_demo = 0")
    if saved_only: clauses.append("s.job_id IS NOT NULL")
    if tracked_only: clauses.append("a.job_id IS NOT NULL")
    if status != "All": clauses.append("a.status = ?"); args.append(status)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    with connection() as db:
        rows = db.execute(f"""SELECT j.*, s.saved_at, a.status AS application_status, a.applied_date, a.notes AS application_notes
            FROM jobs j LEFT JOIN saved_jobs s ON s.job_id=j.id LEFT JOIN applications a ON a.job_id=j.id
            {where} ORDER BY j.is_demo DESC, j.created_at DESC, j.id DESC""", args).fetchall()
    result = []
    for row in rows:
        item = dict(row)
        try: item["skills"] = json.loads(item["skills"])
        except (TypeError, json.JSONDecodeError): item["skills"] = []
        result.append(item)
    return result


def toggle_saved(job_id: int) -> bool:
    with connection() as db:
        exists = db.execute("SELECT 1 FROM saved_jobs WHERE job_id=?", (job_id,)).fetchone()
        if exists:
            db.execute("DELETE FROM saved_jobs WHERE job_id=?", (job_id,))
            return False
        db.execute("INSERT INTO saved_jobs(job_id,saved_at) VALUES(?,?)", (job_id, datetime.now(timezone.utc).isoformat(timespec="seconds")))
        return True


def update_application(job_id: int, status: str, applied_date: str | None = None, notes: str = "") -> None:
    notes = notes or ""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connection() as db:
        db.execute("""INSERT INTO applications(job_id,status,applied_date,notes,updated_at) VALUES(?,?,?,?,?)
            ON CONFLICT(job_id) DO UPDATE SET status=excluded.status,applied_date=excluded.applied_date,notes=excluded.notes,updated_at=excluded.updated_at""",
            (job_id, status, applied_date, notes, now))


def get_profile() -> dict[str, Any]:
    with connection() as db:
        row = db.execute("SELECT * FROM profile WHERE id=1").fetchone()
    result = dict(row) if row else {"id": 1, "full_name": "", "email": "", "target_roles": "[]", "skills": "[]", "locations": "[]", "experience_level": "", "resume_text": "", "field_sources": "{}"}
    for key in ("target_roles", "skills", "locations"):
        try: result[key] = json.loads(result[key])
        except (TypeError, json.JSONDecodeError): result[key] = []
    try: result["field_sources"] = json.loads(result["field_sources"])
    except (TypeError, json.JSONDecodeError): result["field_sources"] = {}
    return result


def save_profile(values: dict[str, Any]) -> None:
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connection() as db:
        current = db.execute("SELECT field_sources FROM profile WHERE id=1").fetchone()
        try: sources = json.loads(current["field_sources"]) if current else {}
        except (TypeError, json.JSONDecodeError): sources = {}
        for key in ("full_name", "email", "target_roles", "skills", "locations", "experience_level", "resume_text"):
            sources[key] = "manual"
        db.execute("""INSERT INTO profile(id,full_name,email,target_roles,skills,locations,experience_level,resume_text,field_sources,updated_at)
            VALUES(1,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET full_name=excluded.full_name,email=excluded.email,
            target_roles=excluded.target_roles,skills=excluded.skills,locations=excluded.locations,
            experience_level=excluded.experience_level,resume_text=excluded.resume_text,
            field_sources=excluded.field_sources,updated_at=excluded.updated_at""",
            (values.get("full_name", ""), values.get("email", ""), json.dumps(values.get("target_roles", [])),
             json.dumps(values.get("skills", [])), json.dumps(values.get("locations", [])),
             values.get("experience_level", ""), values.get("resume_text", ""), json.dumps(sources), now))


def get_resume_profile_details() -> dict[str, Any] | None:
    """Return the structured resume fields the user explicitly confirmed."""
    with connection() as db:
        row = db.execute("SELECT * FROM resume_profile_details WHERE id=1").fetchone()
    if not row:
        return None
    result = dict(row)
    for column, key in (("details_json", "details"), ("field_sources_json", "field_sources")):
        try: result[key] = json.loads(result.pop(column))
        except (TypeError, json.JSONDecodeError): result[key] = {}
    return result


def save_reviewed_resume_details(details: dict[str, Any], upload_id: int, *, replace_existing: bool = False) -> None:
    """Persist reviewed extracted details and only replace mapped profile fields on explicit opt-in."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    data = {
        "full_name": str(details.get("full_name", "")).strip(),
        "email": str(details.get("email", "")).strip(),
        "phone": str(details.get("phone", "")).strip(),
        "professional_summary": str(details.get("professional_summary", "")).strip(),
        "work_experience": details.get("work_experience", []) if isinstance(details.get("work_experience", []), list) else [],
        "technical_skills": details.get("technical_skills", []) if isinstance(details.get("technical_skills", []), list) else [],
        "education": details.get("education", []) if isinstance(details.get("education", []), list) else [],
        "certifications": details.get("certifications", []) if isinstance(details.get("certifications", []), list) else [],
        "projects": details.get("projects", []) if isinstance(details.get("projects", []), list) else [],
        "target_job_roles": details.get("target_job_roles", []) if isinstance(details.get("target_job_roles", []), list) else [],
    }
    source = "reviewed_resume_extraction"
    detail_sources = {key: source for key in data}
    with connection() as db:
        profile = db.execute("SELECT * FROM profile WHERE id=1").fetchone()
        if profile is None:
            db.execute("""INSERT INTO profile
                (id,full_name,email,target_roles,skills,locations,experience_level,resume_text,field_sources,updated_at)
                VALUES(1,'','', '[]','[]','[]','','','{}',?)""", (now,))
            profile = db.execute("SELECT * FROM profile WHERE id=1").fetchone()

        current_name = profile["full_name"]
        current_email = profile["email"]
        try: current_roles = json.loads(profile["target_roles"])
        except (TypeError, json.JSONDecodeError): current_roles = []
        try: current_skills = json.loads(profile["skills"])
        except (TypeError, json.JSONDecodeError): current_skills = []
        try: field_sources = json.loads(profile["field_sources"])
        except (TypeError, json.JSONDecodeError): field_sources = {}

        incoming = {
            "full_name": data["full_name"],
            "email": data["email"],
            "target_roles": data["target_job_roles"],
            "skills": data["technical_skills"],
        }
        current = {"full_name": current_name, "email": current_email, "target_roles": current_roles, "skills": current_skills}
        for key, candidate in incoming.items():
            if candidate and (replace_existing or not current[key]):
                current[key] = candidate
                field_sources[key] = source
            elif current[key] and key not in field_sources:
                field_sources[key] = "manual"

        db.execute("""UPDATE profile SET full_name=?,email=?,target_roles=?,skills=?,field_sources=?,updated_at=? WHERE id=1""",
            (current["full_name"], current["email"], json.dumps(current["target_roles"]),
             json.dumps(current["skills"]), json.dumps(field_sources), now))
        db.execute("""INSERT INTO resume_profile_details
            (id,details_json,field_sources_json,source_resume_upload_id,updated_at) VALUES(1,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET details_json=excluded.details_json,
            field_sources_json=excluded.field_sources_json,source_resume_upload_id=excluded.source_resume_upload_id,
            updated_at=excluded.updated_at""",
            (json.dumps(data, ensure_ascii=False), json.dumps(detail_sources), upload_id, now))


def counts() -> dict[str, int]:
    with connection() as db:
        return {"jobs": db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0],
                "saved": db.execute("SELECT COUNT(*) FROM saved_jobs").fetchone()[0],
                "applications": db.execute("SELECT COUNT(*) FROM applications WHERE status != 'Interested'").fetchone()[0],
                "interviews": db.execute("SELECT COUNT(*) FROM applications WHERE status='Interviewing'").fetchone()[0]}


def store_resume_upload(original_name: str, content: bytes, content_type: str) -> dict[str, Any]:
    """Save a resume under a unique local filename and record it without replacing prior files."""
    if PUBLIC_DEMO_MODE:
        raise PermissionError("Resume uploads are disabled in the public read-only demo.")
    extension = Path(original_name).suffix.casefold()
    if extension not in {".pdf", ".docx"}:
        raise ValueError("Only PDF and DOCX resumes are supported.")
    if not content:
        raise ValueError("The selected resume is empty.")

    safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(original_name).stem).strip("._")
    safe_stem = (safe_stem or "resume")[:100]
    RESUME_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connection() as db:
        reserved_names = {row[0] for row in db.execute("SELECT stored_name FROM resume_uploads")}

    index = 1
    while True:
        suffix = "" if index == 1 else f"_{index}"
        stored_name = f"{safe_stem}{suffix}{extension}"
        destination = RESUME_DIR / stored_name
        if stored_name in reserved_names:
            index += 1
            continue
        try:
            with destination.open("xb") as file:
                file.write(content)
            break
        except FileExistsError:
            index += 1

    record = {
        "original_name": Path(original_name).name,
        "stored_name": stored_name,
        "relative_path": str(destination.relative_to(RESUME_DIR.parent)),
        "size_bytes": len(content),
        "content_type": content_type,
        "uploaded_at": timestamp,
    }
    try:
        with connection() as db:
            cursor = db.execute("""INSERT INTO resume_uploads
                (original_name,stored_name,relative_path,size_bytes,content_type,uploaded_at)
                VALUES(:original_name,:stored_name,:relative_path,:size_bytes,:content_type,:uploaded_at)""", record)
            record["id"] = cursor.lastrowid
    except Exception:
        destination.unlink(missing_ok=True)
        raise
    return record


def list_resume_uploads() -> list[dict[str, Any]]:
    with connection() as db:
        rows = db.execute("SELECT * FROM resume_uploads ORDER BY uploaded_at DESC, id DESC").fetchall()
    return [dict(row) for row in rows]

def delete_resume_upload(upload_id: int) -> dict[str, bool] | None:
    """Delete one saved resume and detach it from profile details without deleting those details."""
    if PUBLIC_DEMO_MODE or DB_PATH.name == "jobhunter_public_demo.db":
        raise PermissionError("Resume deletion is disabled in the public read-only demo.")
    if not isinstance(upload_id, int) or upload_id <= 0:
        raise ValueError("A valid resume ID is required.")

    with connection() as db:
        row = db.execute(
            "SELECT stored_name FROM resume_uploads WHERE id = ?", (upload_id,)
        ).fetchone()
        if row is None:
            return None

        stored_name = row["stored_name"]
        candidate = (RESUME_DIR / stored_name).resolve()
        if Path(stored_name).name != stored_name or candidate.parent != RESUME_DIR.resolve():
            raise ValueError("The resume path is invalid; no records or files were deleted.")

        db.execute(
            "UPDATE resume_profile_details SET source_resume_upload_id = NULL WHERE source_resume_upload_id = ?",
            (upload_id,),
        )
        db.execute("DELETE FROM resume_uploads WHERE id = ?", (upload_id,))

    file_removed = False
    if candidate.is_file():
        candidate.unlink()
        file_removed = True

    return {"deleted": True, "file_removed": file_removed}


def import_live_jobs(jobs: list[dict[str, Any]]) -> dict[str, int]:
    """Insert or refresh live jobs using dates supplied by the source board."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    inserted = updated = skipped = 0

    with connection() as db:
        for job in jobs:
            required = ("source", "source_id", "title", "company")
            if any(not str(job.get(key, "")).strip() for key in required):
                skipped += 1
                continue

            values = {
                "source": job["source"],
                "source_id": str(job["source_id"]),
                "title": str(job["title"]).strip(),
                "company": str(job["company"]).strip(),
                "location": job.get("location", ""),
                "work_mode": job.get("work_mode", "Not specified"),
                "employment_type": job.get("employment_type", "Not specified"),
                "experience": job.get("experience", ""),
                "salary": job.get("salary", ""),
                "description": job.get("description", ""),
                "skills": json.dumps(job.get("skills", []), ensure_ascii=False),
                "url": job.get("url", ""),
                "is_demo": 0,
                "created_at": now,
                "posted_at": str(job.get("posted_at") or ""),
                "last_updated_at": str(job.get("last_updated_at") or ""),
                "last_seen_at": now,
            }
            exists = db.execute(
                "SELECT posted_at,last_updated_at FROM jobs WHERE source=? AND source_id=?",
                (values["source"], values["source_id"]),
            ).fetchone()
            db.execute("""
                INSERT INTO jobs
                (source, source_id, title, company, location, work_mode,
                 employment_type, experience, salary, description, skills,
                 url, is_demo, created_at, posted_at, last_updated_at, last_seen_at)
                VALUES
                (:source, :source_id, :title, :company, :location, :work_mode,
                 :employment_type, :experience, :salary, :description, :skills,
                 :url, :is_demo, :created_at, :posted_at, :last_updated_at, :last_seen_at)
                ON CONFLICT(source, source_id) DO UPDATE SET
                    title=excluded.title, company=excluded.company,
                    location=excluded.location, work_mode=excluded.work_mode,
                    employment_type=excluded.employment_type,
                    experience=excluded.experience, salary=excluded.salary,
                    description=excluded.description, skills=excluded.skills,
                    url=excluded.url,
                    posted_at=CASE WHEN excluded.posted_at!='' THEN excluded.posted_at ELSE jobs.posted_at END,
                    last_updated_at=CASE WHEN excluded.last_updated_at!='' THEN excluded.last_updated_at ELSE jobs.last_updated_at END,
                    last_seen_at=excluded.last_seen_at
            """, values)
            if exists is None:
                inserted += 1
            elif (values["posted_at"] and values["posted_at"] != exists["posted_at"]) or (
                values["last_updated_at"] and values["last_updated_at"] != exists["last_updated_at"]
            ):
                updated += 1
            else:
                skipped += 1

    return {"inserted": inserted, "updated": updated, "skipped": skipped}
