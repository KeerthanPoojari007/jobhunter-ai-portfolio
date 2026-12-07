"""Synthetic-only tests for offline PDF extraction and resume review persistence."""
from __future__ import annotations

import tempfile
import unittest
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile
from pathlib import Path
from unittest.mock import patch

import pymupdf
import config
from streamlit.testing.v1 import AppTest

import database
from resume_parsing import DOCXResumeError, PDFResumeError, ScannedOrEmptyPDFError, extract_docx_text, extract_pdf_text, parse_resume_text
from resume_parsing import parser as resume_parser


def make_pdf(text: str = "") -> bytes:
    document = pymupdf.open()
    page = document.new_page()
    if text:
        page.insert_text((72, 72), text, fontsize=10, lineheight=1.4)
    payload = document.tobytes()
    document.close()
    return payload


def make_docx(text: str) -> bytes:
    from xml.sax.saxutils import escape

    body = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{escape(line)}</w:t></w:r></w:p>'
        for line in text.splitlines()
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f'<w:body>{body}</w:body></w:document>'
    )
    buffer = BytesIO()
    with ZipFile(buffer, "w", ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


SAMPLE_RESUME = """Maya Patel
maya.patel@example.com
+91 98765 43210
Professional Summary
Data analyst experienced in building dashboards and improving reporting workflows.
Work Experience
Senior Data Analyst | Acme Analytics
Jan 2021 - Present
- Built weekly product dashboards for internal teams.
- Automated recurring reports using Python.
Junior Analyst | Example Labs
Jul 2018 - Dec 2020
- Prepared monthly sales reports.
Technical Skills
Python, SQL, Power BI, Excel
Education
Bachelor of Science, Statistics | Example University | 2014 - 2018
Certifications
Microsoft Power BI Data Analyst Associate
Projects
Sales Dashboard | Built a dashboard for monthly sales trends
Target Roles
Senior Data Analyst
Product Data Analyst"""

REVIEW_UI_RESUME = """Maya Patel
maya.patel@example.com
Professional Summary
Data analyst with experience building reporting tools.
WORK EXPERIENCE
Senior Data Analyst | Northwind Labs | Jan 2022 - Present
- Built a reporting API with Python and FastAPI.
- Stored metrics in PostgreSQL and deployed with Docker.
INTERNSHIPS
Data Analyst Intern | Contoso Group | Jun 2020 - Dec 2021
- Prepared monthly reports using SQL.
PROJECTS
Sales Insights Dashboard
- Created a dashboard in Power BI and Python.
- Used pandas to prepare monthly sales data.
Inventory Portal
- Built a searchable inventory tool using React and TypeScript.
EDUCATION
Bachelor of Science, Statistics | Example University | 2016 – 2020
ACHIEVEMENTS
- Recognized for improving report turnaround time.
- Led a student analytics competition team.
ADDITIONAL INFORMATION
Hobbies: hiking; Languages: English and Hindi
CERTIFICATIONS & LICENSES
Microsoft Power BI Data Analyst Associate"""


class ResumeParserTests(unittest.TestCase):
    def test_extracts_text_and_supported_fields_from_synthetic_pdf(self) -> None:
        text, page_count = extract_pdf_text(make_pdf(SAMPLE_RESUME))
        parsed = parse_resume_text(text)

        self.assertEqual(page_count, 1)
        self.assertEqual(parsed["full_name"], "Maya Patel")
        self.assertEqual(parsed["email"], "maya.patel@example.com")
        self.assertEqual(parsed["phone"], "+91 98765 43210")
        self.assertIn("dashboards", parsed["professional_summary"])
        self.assertEqual(parsed["work_experience"][0]["job_title"], "Senior Data Analyst")
        self.assertEqual(parsed["work_experience"][0]["company"], "Acme Analytics")
        self.assertEqual(parsed["work_experience"][0]["dates"], "Jan 2021 - Present")
        self.assertIn("Automated recurring reports using Python.", parsed["work_experience"][0]["responsibilities"])
        self.assertEqual(parsed["technical_skills"], ["Python", "SQL", "Power BI", "Excel"])
        self.assertIn("Bachelor of Science, Statistics | Example University | 2014 - 2018", parsed["education"])
        self.assertEqual(parsed["certifications"], ["Microsoft Power BI Data Analyst Associate"])
        self.assertEqual(parsed["projects"][0]["name"], "Sales Dashboard")
        self.assertEqual(parsed["target_job_roles"], ["Senior Data Analyst", "Product Data Analyst"])

    def test_docx_text_is_extracted_and_parsed_locally(self) -> None:
        text = extract_docx_text(make_docx(SAMPLE_RESUME))
        parsed = parse_resume_text(text)

        self.assertIn("Maya Patel", text)
        self.assertEqual(parsed["email"], "maya.patel@example.com")
        self.assertEqual(parsed["technical_skills"], ["Python", "SQL", "Power BI", "Excel"])
        self.assertEqual(parsed["certifications"], ["Microsoft Power BI Data Analyst Associate"])
        self.assertEqual(parsed["projects"][0]["name"], "Sales Dashboard")

    def test_corrupt_or_empty_docx_has_clear_error(self) -> None:
        with self.assertRaisesRegex(DOCXResumeError, "could not be opened as a DOCX"):
            extract_docx_text(b"not a DOCX")
        with self.assertRaisesRegex(DOCXResumeError, "empty"):
            extract_docx_text(b"")

    def test_saved_docx_parser_marks_current_version(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "resume.docx"
            path.write_bytes(make_docx(SAMPLE_RESUME))
            parsed = resume_parser.parse_saved_docx(path)
        self.assertEqual(parsed["parser_version"], resume_parser.PARSER_VERSION)
        self.assertGreater(parsed["character_count"], 0)

    def test_explicit_target_roles_only(self) -> None:
        parsed = parse_resume_text("Maya Patel\nWork Experience\nData Analyst at Example Labs\n2020 - 2024\n- Built reports")
        self.assertEqual(parsed["target_job_roles"], [])

    def test_resume_section_boundaries_project_grouping_certifications_and_experience(self) -> None:
        synthetic = """Jordan Lee
WORK EXPERIENCE
Senior Data Analyst – Northwind Labs | Jan 2022 – Present
- Built a reporting API with Python and FastAPI.
- Stored metrics in PostgreSQL and deployed with Docker.
INTERNSHIPS
Data Analyst Intern – Contoso Group | Jun 2020 – Dec 2021
- Prepared monthly reports using SQL.
PROJECTS
Sales Insights Dashboard
- Created a dashboard in Power BI and Python.
- Used pandas to prepare monthly sales data.
Inventory Portal: Built using React and TypeScript.
EDUCATION
Bachelor of Science, Statistics | Example University | 2016 – 2020
ACHIEVEMENTS
- Recognized for improving report turnaround time.
- Led a student analytics competition team.
ADDITIONAL INFORMATION
Languages: English and Hindi
Certification: AWS Certified Cloud Practitioner
CERTIFICATIONS & LICENSES
Microsoft Power BI Data Analyst Associate"""
        parsed = parse_resume_text(synthetic)

        self.assertEqual(parsed["education"], ["Bachelor of Science, Statistics | Example University | 2016 – 2020"])
        self.assertEqual(parsed["achievements"], [
            "Recognized for improving report turnaround time.",
            "Led a student analytics competition team.",
        ])
        self.assertEqual(parsed["additional_information"], ["Languages: English and Hindi"])
        self.assertEqual(parsed["certifications"], [
            "AWS Certified Cloud Practitioner", "Microsoft Power BI Data Analyst Associate",
        ])
        self.assertEqual(len(parsed["projects"]), 2)
        self.assertEqual(parsed["projects"][0]["name"], "Sales Insights Dashboard")
        self.assertIn("Created a dashboard", parsed["projects"][0]["details"])
        self.assertIn("Used pandas", parsed["projects"][0]["details"])
        self.assertEqual(parsed["projects"][0]["technologies"], "Power BI, Python, Pandas")
        self.assertEqual(parsed["projects"][1]["name"], "Inventory Portal")
        self.assertEqual(parsed["projects"][1]["details"], "Built using React and TypeScript.")
        self.assertEqual(parsed["projects"][1]["technologies"], "React, TypeScript")
        self.assertEqual(len(parsed["work_experience"]), 2)
        self.assertEqual(parsed["work_experience"][0], {
            "job_title": "Senior Data Analyst", "company": "Northwind Labs",
            "dates": "Jan 2022 – Present",
            "responsibilities": [
                "Built a reporting API with Python and FastAPI.",
                "Stored metrics in PostgreSQL and deployed with Docker.",
            ],
        })
        self.assertEqual(parsed["work_experience"][1]["job_title"], "Data Analyst Intern")
        self.assertEqual(parsed["work_experience"][1]["company"], "Contoso Group")
        self.assertEqual(parsed["work_experience"][1]["dates"], "Jun 2020 – Dec 2021")
        self.assertEqual(parsed["work_experience"][1]["responsibilities"], ["Prepared monthly reports using SQL."])

    def test_certifications_stay_empty_when_resume_has_no_credential_cue(self) -> None:
        parsed = parse_resume_text(
            "Jordan Lee\nADDITIONAL INFORMATION\nLanguages: English\nACHIEVEMENTS\nWon a school competition"
        )
        self.assertEqual(parsed["certifications"], [])
        self.assertEqual(parsed["achievements"], ["Won a school competition"])

    def test_empty_or_scanned_pdf_has_clear_message(self) -> None:
        with self.assertRaisesRegex(ScannedOrEmptyPDFError, "No selectable text"):
            extract_pdf_text(make_pdf())

    def test_corrupt_pdf_is_reported_without_throwing_mupdf_details(self) -> None:
        with self.assertRaisesRegex(PDFResumeError, "could not be opened as a PDF"):
            extract_pdf_text(b"not a PDF")


class ResumeProfilePersistenceTests(unittest.TestCase):
    def test_additive_schema_and_explicit_merge_preserve_manual_data_and_records(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            db_path = root / "test.db"
            with (
                patch.object(database, "DB_PATH", db_path),
                patch.object(database, "DATA_DIR", root),
                patch.object(database, "PUBLIC_DEMO_MODE", False),
            ):
                # Simulate an older profile schema to exercise the safe additive migration.
                with database.connection() as db:
                    db.execute("""CREATE TABLE profile (
                        id INTEGER PRIMARY KEY CHECK(id=1),full_name TEXT NOT NULL DEFAULT '',email TEXT NOT NULL DEFAULT '',
                        target_roles TEXT NOT NULL DEFAULT '[]',skills TEXT NOT NULL DEFAULT '[]',locations TEXT NOT NULL DEFAULT '[]',
                        experience_level TEXT NOT NULL DEFAULT '',resume_text TEXT NOT NULL DEFAULT '',updated_at TEXT NOT NULL)""")
                    db.execute("INSERT INTO profile(id,full_name,email,updated_at) VALUES(1,'Manual Name','manual@example.com','old')")
                database.init_db()
                with database.connection() as db:
                    columns = {row["name"] for row in db.execute("PRAGMA table_info(profile)")}
                    self.assertIn("field_sources", columns)
                    self.assertEqual(db.execute("SELECT full_name FROM profile WHERE id=1").fetchone()[0], "Manual Name")

                # Include existing job, saved-job, and application rows in this isolated database.
                with database.connection() as db:
                    db.execute("""INSERT INTO jobs(source,source_id,title,company,created_at)
                        VALUES('test','one','Data Analyst','Example Co','now')""")
                    job_id = db.execute("SELECT id FROM jobs WHERE source='test'").fetchone()[0]
                    db.execute("INSERT INTO saved_jobs(job_id,saved_at) VALUES(?, 'now')", (job_id,))
                    db.execute("INSERT INTO applications(job_id,status,updated_at) VALUES(?, 'Applied', 'now')", (job_id,))
                    db.execute("""INSERT INTO resume_uploads(original_name,stored_name,relative_path,size_bytes,content_type,uploaded_at)
                        VALUES('synthetic.pdf','synthetic.pdf','resumes/synthetic.pdf',100,'application/pdf','now')""")
                    upload_id = db.execute("SELECT id FROM resume_uploads WHERE stored_name='synthetic.pdf'").fetchone()[0]

                details = {
                    "full_name": "Extracted Name", "email": "extract@example.com", "phone": "+1 555 0100",
                    "professional_summary": "Text from synthetic resume.", "work_experience": [],
                    "technical_skills": ["Python"], "education": [], "certifications": [], "projects": [],
                    "target_job_roles": ["Data Analyst"],
                }
                database.save_reviewed_resume_details(details, upload_id, replace_existing=False)
                profile = database.get_profile()
                self.assertEqual(profile["full_name"], "Manual Name")
                self.assertEqual(profile["email"], "manual@example.com")
                self.assertEqual(profile["skills"], ["Python"])
                self.assertEqual(profile["field_sources"]["full_name"], "manual")
                self.assertEqual(profile["field_sources"]["skills"], "reviewed_resume_extraction")
                saved_details = database.get_resume_profile_details()
                self.assertEqual(saved_details["details"], details)
                self.assertEqual(saved_details["field_sources"]["phone"], "reviewed_resume_extraction")

                database.save_reviewed_resume_details(details, upload_id, replace_existing=True)
                profile = database.get_profile()
                self.assertEqual(profile["full_name"], "Extracted Name")
                self.assertEqual(profile["email"], "extract@example.com")
                self.assertEqual(profile["field_sources"]["full_name"], "reviewed_resume_extraction")
                with database.connection() as db:
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM saved_jobs").fetchone()[0], 1)
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM applications").fetchone()[0], 1)
                    self.assertEqual(db.execute("SELECT COUNT(*) FROM resume_uploads").fetchone()[0], 1)

    def test_saved_docx_uses_editable_review_before_profile_save(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            resume_dir = root / "resumes"
            resume_dir.mkdir()
            with (
                patch.object(config, "DB_PATH", root / "jobhunter.db"),
                patch.object(config, "DATA_DIR", root),
                patch.object(config, "RESUME_DIR", resume_dir),
                patch.object(database, "DB_PATH", root / "jobhunter.db"),
                patch.object(database, "DATA_DIR", root),
                patch.object(database, "RESUME_DIR", resume_dir),
                patch.object(database, "PUBLIC_DEMO_MODE", False),
                patch.object(config, "PUBLIC_DEMO_MODE", False),
            ):
                database.init_db()
                upload = database.store_resume_upload(
                    "synthetic-review.docx", make_docx(SAMPLE_RESUME),
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )

                app = AppTest.from_file(
                    str(Path(__file__).resolve().parents[1] / "app.py"),
                    default_timeout=20,
                ).run()
                app.session_state["page"] = "Resume Profile"
                app.run()
                app.button(key="parse_saved_resume").click().run()

                self.assertFalse(app.exception, app.exception)
                review = app.session_state["resume_parse_reviews"][str(upload["id"])]
                self.assertEqual(review["parser_version"], resume_parser.PARSER_VERSION)
                self.assertEqual(review["email"], "maya.patel@example.com")
                self.assertTrue(any(widget.label == "Professional summary" for widget in app.text_area))
                self.assertIsNone(database.get_resume_profile_details())
                self.assertEqual(database.get_profile()["full_name"], "")


    def test_resume_profile_review_uses_synthetic_pdf_and_preserves_manual_fields(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            resume_dir = root / "resumes"
            resume_dir.mkdir()
            with (
                patch.object(config, "DB_PATH", root / "jobhunter.db"),
                patch.object(config, "DATA_DIR", root),
                patch.object(config, "RESUME_DIR", resume_dir),
                patch.object(database, "DB_PATH", root / "jobhunter.db"),
                patch.object(database, "DATA_DIR", root),
                patch.object(database, "RESUME_DIR", resume_dir),
                patch.object(database, "PUBLIC_DEMO_MODE", False),
                patch.object(config, "PUBLIC_DEMO_MODE", False),
            ):
                database.init_db()
                database.save_profile({
                    "full_name": "Manual Owner", "email": "manual@example.test",
                    "target_roles": ["Existing Role"], "skills": ["Existing Skill"],
                    "locations": ["Remote"], "experience_level": "3–5 years", "resume_text": "Manual note",
                })
                upload = database.store_resume_upload("synthetic-review.pdf", make_pdf(REVIEW_UI_RESUME), "application/pdf")

                app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=20).run()
                app.session_state["page"] = "Resume Profile"
                app.run()
                self.assertFalse(app.exception, app.exception)

                # A previously rendered review may outlive parser code in a running
                # Streamlit session. Confirm old versions are hidden until re-parsed.
                stale = parse_resume_text("Jordan Lee\nEducation\nStale result")
                stale["parser_version"] = "2"
                app.session_state["resume_parse_reviews"] = {str(upload["id"]): stale}
                app.run()
                self.assertIn("older parser version", " ".join(item.value for item in app.warning))
                self.assertFalse(any(widget.label == "Achievements · one item per line" for widget in app.text_area))

                app.button(key="parse_saved_resume").click().run()
                self.assertFalse(app.exception, app.exception)
                review = app.session_state["resume_parse_reviews"][str(upload["id"])]
                self.assertEqual(review["parser_version"], resume_parser.PARSER_VERSION)
                self.assertEqual(len(review["education"]), 1)
                self.assertTrue(review["education"][0].startswith("Bachelor of Science, Statistics | Example University | 2016"))
                self.assertNotIn("Hobbies", " ".join(review["education"]))
                self.assertEqual(review["achievements"], [
                    "Recognized for improving report turnaround time.",
                    "Led a student analytics competition team.",
                ])
                self.assertEqual(review["additional_information"], ["Hobbies: hiking; Languages: English and Hindi"])
                self.assertEqual(len(review["projects"]), 2)
                self.assertEqual(review["projects"][0]["name"], "Sales Insights Dashboard")
                self.assertIn("Created a dashboard", review["projects"][0]["details"])
                self.assertEqual(review["projects"][0]["technologies"], "Power BI, Python, Pandas")
                self.assertEqual(len(review["work_experience"]), 2)
                self.assertTrue(all(row["job_title"] and row["company"] and row["dates"] and row["responsibilities"] for row in review["work_experience"]))

                text_areas = {widget.label: widget.value for widget in app.text_area}
                self.assertEqual(text_areas["Education · one item per line"], review["education"][0])
                self.assertEqual(text_areas["Achievements · one item per line"], "\n".join(review["achievements"]))
                self.assertEqual(text_areas["Additional information · one item per line"], review["additional_information"][0])
                experience_editor = next(widget for widget in app.data_editor if widget.key == f"resume_review_{upload['id']}_experience")
                self.assertEqual(len(experience_editor.value), 2)
                self.assertEqual(experience_editor.value.iloc[0]["Company"], "Northwind Labs")
                project_editor = next(widget for widget in app.data_editor if widget.key == f"resume_review_{upload['id']}_projects")
                self.assertEqual(len(project_editor.value), 2)
                self.assertEqual(project_editor.value.iloc[0]["name"], "Sales Insights Dashboard")
                self.assertIn("Created a dashboard", project_editor.value.iloc[0]["details"])
                self.assertEqual(project_editor.value.iloc[0]["technologies"], "Power BI, Python, Pandas")

                name_widget = next(widget for widget in app.get("text_input") if widget.label == "Full name")
                self.assertEqual(name_widget.value, "Maya Patel")

                profile = database.get_profile()
                self.assertEqual(profile["full_name"], "Manual Owner")
                self.assertEqual(profile["email"], "manual@example.test")
                self.assertEqual(profile["skills"], ["Existing Skill"])
                self.assertEqual(profile["target_roles"], ["Existing Role"])
                self.assertEqual(profile["resume_text"], "Manual note")
                self.assertEqual(profile["field_sources"]["full_name"], "manual")
                self.assertIsNone(database.get_resume_profile_details())


if __name__ == "__main__":
    unittest.main()
