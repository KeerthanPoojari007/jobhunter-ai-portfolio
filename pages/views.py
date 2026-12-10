"""User-facing page layouts and reusable job cards."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote_plus
from html import escape
from io import BytesIO
import importlib
import json
import re
from pathlib import Path
import zipfile

import pandas as pd
import streamlit as st

from config import APPLICATION_STATUSES, LINKEDIN_ALERTS_FEED_URL, MAX_RESUME_UPLOAD_BYTES, PUBLIC_DEMO_MODE, RESUME_DIR
from database import counts, delete_resume_upload, get_profile, get_resume_profile_details, list_jobs, list_resume_uploads, save_profile, save_reviewed_resume_details, store_resume_upload, toggle_saved, update_application
from database import import_live_jobs
from sources import company_boards
from sources import public_boards
from sources.linkedin_alerts import LinkedInAlertsAdapter
from sources.gmail_alerts import GmailLinkedInAlertsAdapter
from sources.location_rules import india_bengaluru_eligible, workday_bengaluru_eligible
company_boards = importlib.reload(company_boards)
public_boards = importlib.reload(public_boards)
fetch_company_jobs = company_boards.fetch_company_jobs
fetch_public_jobs = public_boards.fetch_public_jobs


@st.cache_data(ttl=300, show_spinner=False)
def _cached_public_demo_fetch(query: str, city: str) -> dict:
    """Share-cache public feed responses across visitors; never cache visitor profile data."""
    return _fetch_public_demo_jobs(query, city)


def _fetch_public_demo_jobs(query: str, city: str) -> dict:
    """Fetch approved sources without caching a visitor's custom role query."""
    source_errors = {}
    company_result = {"jobs_by_source": {}, "errors": {}}
    try:
        company_result = company_boards.fetch_company_jobs_detailed()
        source_errors.update(company_result.get("errors", {}))
    except Exception as exc:
        source_errors["Company career feeds"] = str(exc)

    try:
        public_result = fetch_public_jobs(query, city)
    except Exception as exc:
        public_result = {
            "Youth4work": [], "Jobicy": [], "Remote OK": [],
            "Himalayas": [], "YubHub": [], "errors": {"Public feeds": str(exc)}
        }
    source_errors.update(public_result.get("errors", {}))
    source_jobs = {
        **company_result.get("jobs_by_source", {}),
        "Youth4work": public_result.get("Youth4work", []),
        "Jobicy": public_result.get("Jobicy", []),
        "Remote OK": public_result.get("Remote OK", []),
        "Himalayas": public_result.get("Himalayas", []),
        "YubHub": public_result.get("YubHub", []),
    }
    return {"source_jobs": source_jobs, "errors": source_errors}


def _public_trial_values(roles_text: str, skills_text: str, experience: str) -> dict:
    """Build bounded, session-only trial criteria from visitor-entered text."""
    def split_values(value: str, limit: int) -> list[str]:
        values = []
        seen = set()
        for item in re.split(r"[,;\n]", str(value or "")):
            cleaned = " ".join(item.split())[:80]
            key = cleaned.casefold()
            if cleaned and key not in seen:
                values.append(cleaned)
                seen.add(key)
            if len(values) >= limit:
                break
        return values

    allowed_experience = {"", "Entry level", "1–3 years", "3–5 years", "5–8 years", "8+ years"}
    return {
        "target_roles": split_values(roles_text, 5),
        "skills": split_values(skills_text, 30),
        "locations": ["Bengaluru"],
        "experience_level": experience if experience in allowed_experience else "",
        "resume_text": "",
    }


def _job_location_eligible(job: dict) -> bool:
    source = str(job.get('source') or '').casefold()

    if source.startswith('workday'):
        return workday_bengaluru_eligible(job)

    return india_bengaluru_eligible(job)


def _normalize_public_session_jobs(jobs: list[dict]) -> list[dict]:
    """Shape eligible public listings for cards without inventing dates or writing to SQLite."""
    normalized = []
    seen = set()
    observed_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for job in jobs:
        required = ("source", "source_id", "title", "company")
        if any(not str(job.get(key, "")).strip() for key in required):
            continue
        if not _job_location_eligible(job):
            continue
        key = (str(job["source"]).strip(), str(job["source_id"]).strip())
        if key in seen:
            continue
        seen.add(key)
        raw_skills = job.get("skills", [])
        if isinstance(raw_skills, str):
            try:
                decoded_skills = json.loads(raw_skills)
                raw_skills = decoded_skills if isinstance(decoded_skills, list) else raw_skills.split(",")
            except json.JSONDecodeError:
                raw_skills = raw_skills.split(",")
        if not isinstance(raw_skills, (list, tuple, set)):
            raw_skills = []
        normalized.append({
            "id": -(len(normalized) + 1),
            "source": key[0],
            "source_id": key[1],
            "title": str(job["title"]).strip(),
            "company": str(job["company"]).strip(),
            "location": str(job.get("location") or ""),
            "work_mode": str(job.get("work_mode") or "Not specified"),
            "employment_type": str(job.get("employment_type") or "Not specified"),
            "experience": str(job.get("experience") or ""),
            "salary": str(job.get("salary") or ""),
            "description": str(job.get("description") or ""),
            "skills": [str(skill).strip() for skill in raw_skills if str(skill).strip()],
            "url": str(job.get("url") or ""),
            "is_demo": 0,
            "posted_at": str(job.get("posted_at") or ""),
            "last_updated_at": str(job.get("last_updated_at") or ""),
            "last_seen_at": observed_at,
            "application_status": "Not tracked",
            "applied_date": None,
        })
    return normalized


def _store_live_fetch_results(
    jobs: list[dict], signature: tuple[str, str], *, public_demo: bool,
    session_state: dict | None = None,
) -> dict[str, int]:
    if public_demo:
        state = st.session_state if session_state is None else session_state
        state["public_live_jobs"] = _normalize_public_session_jobs(jobs)
        state["public_live_signature"] = signature
        return {"inserted": 0, "updated": 0, "skipped": 0}
    return import_live_jobs(jobs)


def _public_job_matches_filters(job: dict, filters: dict[str, str]) -> bool:
    if not _job_location_eligible(job):
        return False
    query = filters.get("query", "").strip().casefold()
    if query:
        skills = job.get("skills", [])
        haystack = " ".join((
            str(job.get("title", "")), str(job.get("company", "")),
            str(job.get("description", "")), " ".join(map(str, skills)),
        )).casefold()
        if query not in haystack:
            return False
    location_filter = filters.get("location", "").strip().casefold()
    location = str(job.get("location", "")).casefold()
    mode = str(job.get("work_mode", "")).casefold()
    if location_filter:
        if location_filter in {"bengaluru", "bangalore"}:
            direct_match = "bengaluru" in location or "bangalore" in location
            india_remote = "remote" in mode and "india" in location
            if not (direct_match or india_remote):
                return False
        elif location_filter not in location:
            return False
    work_mode = filters.get("work_mode", "All")
    if work_mode != "All" and str(job.get("work_mode", "Not specified")) != work_mode:
        return False
    employment = filters.get("employment_type", "All")
    if employment != "All" and str(job.get("employment_type", "Not specified")) != employment:
        return False
    return True
from exports import jobs_to_xlsx
from matching import scoring as matching_scoring, sorting as matching_sorting
from matching.skill_gap import analyze_job_skill_gaps, analyze_overall_skill_gaps, extract_job_requirements
from resume_parsing import parser as resume_parser



def _heading(kicker: str, title: str, text: str) -> None:
    st.markdown(f'<div class="eyebrow">{escape(kicker)}</div>', unsafe_allow_html=True)
    st.title(title)
    st.markdown(f'<p class="small-muted">{escape(text)}</p>', unsafe_allow_html=True)


def _profile_role_queries(profile: dict, resume_details: dict | None = None) -> list[str]:
    """Collect explicit target titles plus a small profile-grounded set of related searches."""
    role_values = list(profile.get("target_roles", []) or [])
    if resume_details:
        role_values.extend(resume_details.get("target_job_roles", []) or [])
    result: list[str] = []
    seen: set[str] = set()
    for value in role_values:
        role = str(value or "").strip()
        key = " ".join(role.split()).casefold()
        if key and key not in seen:
            seen.add(key)
            result.append(" ".join(role.split()))
    if not result:
        result = [
            "Data Analyst", "Business Analyst", "Data QA", "Quality Analyst",
            "Research Analyst", "Operations Analyst", "LLM Evaluator",
            "Data Annotation", "AI Data Curation",
        ]
        seen = {role.casefold() for role in result}

    role_text = " ".join(result).casefold()
    skill_values = profile.get("skills", []) or []
    if isinstance(skill_values, str):
        skill_values = [skill_values]
    resume_skills = (resume_details or {}).get("technical_skills", []) or []
    if isinstance(resume_skills, str):
        resume_skills = [resume_skills]
    skill_text = " ".join(str(skill) for skill in [*skill_values, *resume_skills]).casefold()
    related_roles: list[str] = []

    if any(term in role_text for term in ("data analyst", "business analyst")):
        related_roles.extend(("Business Intelligence Analyst", "Product Analyst", "Reporting Analyst"))
    if "data qa" in role_text or "quality analyst" in role_text or "data validation" in skill_text:
        related_roles.append("Data Quality Analyst")
    if any(term in role_text for term in ("llm evaluator", "ai evaluator", "data annotation")) or any(
        term in skill_text for term in ("llm evaluation", "data annotation", "data curation")
    ):
        related_roles.append("AI Data Trainer")

    for role in related_roles:
        key = role.casefold()
        if key not in seen:
            seen.add(key)
            result.append(role)
    return result


def _format_file_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


def _validate_resume(filename: str, content: bytes) -> str | None:
    extension = Path(filename).suffix.casefold()
    if extension not in {".pdf", ".docx"}:
        return "Choose a PDF or DOCX file."
    if not content:
        return "The selected file is empty."
    if len(content) > MAX_RESUME_UPLOAD_BYTES:
        return f"The file is larger than the {_format_file_size(MAX_RESUME_UPLOAD_BYTES)} limit."
    if extension == ".pdf":
        if b"%PDF-" not in content[:1024]:
            return "This file has a .pdf extension but does not appear to be a valid PDF."
        return None

    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            names = set(archive.namelist())
            if "[Content_Types].xml" not in names or "word/document.xml" not in names:
                return "This file has a .docx extension but is missing required Word document content."
            if archive.testzip() is not None:
                return "The DOCX archive is damaged and could not be validated."
    except (zipfile.BadZipFile, OSError):
        return "This file has a .docx extension but is not a valid DOCX document."
    return None


def _resume_upload_section() -> None:
    if PUBLIC_DEMO_MODE:
        st.info("Resume uploads and parsing are disabled in this read-only public demo.")
        return
    st.divider()
    st.subheader("Resume upload")
    st.markdown("Upload a PDF or DOCX to keep a local copy with your profile. Files stay on this computer; no AI parsing or external upload is performed.")
    st.caption("Maximum file size: 15 MB. Each save gets a unique filename, so existing resumes are preserved.")

    selected = st.file_uploader(
        "Choose a resume file",
        type=["pdf", "docx"],
        max_upload_size=15,
        key="resume_file_upload",
        help="Supported formats: PDF and DOCX. Maximum size: 15 MB.",
    )
    if selected is not None:
        payload = selected.getvalue()
        st.write(f"**Selected file:** {selected.name}  ·  **Size:** {_format_file_size(len(payload))}")
        validation_error = _validate_resume(selected.name, payload)
        if validation_error:
            st.error(validation_error)
        elif st.button("Save resume locally", key="save_resume_upload", type="secondary"):
            try:
                record = store_resume_upload(selected.name, payload, selected.type or "application/octet-stream")
                st.success(f"Saved as `resumes/{record['stored_name']}`. Your previous resume files were left unchanged.")
            except (OSError, ValueError) as error:
                st.error(f"Could not save the resume: {error}")

    saved_resumes = list_resume_uploads()
    if saved_resumes:
        st.markdown("**Saved resume files**")
        profile_details = get_resume_profile_details()
        confirmed_source_id = profile_details.get("source_resume_upload_id") if profile_details else None
        confirm_id = st.session_state.get("confirm_delete_resume_id")

        for resume_file in saved_resumes:
            resume_id = int(resume_file["id"])
            file_col, action_col = st.columns([5, 1])
            with file_col:
                st.markdown(
                    f"**{escape(resume_file['original_name'])}** ? {_format_file_size(resume_file['size_bytes'])}"
                    f" ? saved as `resumes/{escape(resume_file['stored_name'])}`"
                )
                if confirmed_source_id == resume_id:
                    st.caption("Source of your confirmed profile details. Deleting the file will keep those details.")

            with action_col:
                if st.button("Delete", key=f"delete_resume_{resume_id}", type="secondary"):
                    st.session_state["confirm_delete_resume_id"] = resume_id
                    confirm_id = resume_id

            if confirm_id == resume_id:
                st.warning(f"Delete **{escape(resume_file['original_name'])}**? This cannot be undone.")
                confirm_col, cancel_col = st.columns(2)
                with confirm_col:
                    if st.button("Confirm delete", key=f"confirm_delete_resume_{resume_id}", type="primary"):
                        try:
                            result = delete_resume_upload(resume_id)
                            if result is None:
                                st.error("This resume record no longer exists.")
                            else:
                                reviews = st.session_state.get("resume_parse_reviews", {})
                                reviews.pop(str(resume_id), None)
                                for state_key in list(st.session_state.keys()):
                                    if state_key.startswith(f"resume_review_{resume_id}_"):
                                        st.session_state.pop(state_key, None)
                                selected_resume = st.session_state.get("resume_parse_file_choice")
                                if isinstance(selected_resume, dict) and selected_resume.get("id") == resume_id:
                                    st.session_state.pop("resume_parse_file_choice", None)
                                st.session_state.pop("confirm_delete_resume_id", None)
                                if result["file_removed"]:
                                    st.success("Resume deleted. Your confirmed profile details were preserved.")
                                else:
                                    st.success("Resume record deleted. The file was already missing; your confirmed profile details were preserved.")
                                st.rerun()
                        except (OSError, ValueError, PermissionError) as error:
                            st.error(f"Could not delete the resume: {error}")
                with cancel_col:
                    if st.button("Cancel", key=f"cancel_delete_resume_{resume_id}"):
                        st.session_state.pop("confirm_delete_resume_id", None)
                        st.rerun()
    else:
        st.caption("No resume files have been saved yet.")

    _resume_parsing_section()


def _experience_editor_rows(values: list[dict]) -> pd.DataFrame:
    columns = ["Job title", "Company", "Dates", "Responsibilities"]
    rows = [{
        "Job title": item.get("job_title", ""),
        "Company": item.get("company", ""),
        "Dates": item.get("dates", ""),
        "Responsibilities": "\n".join(item.get("responsibilities", [])),
    } for item in values]
    return pd.DataFrame(rows, columns=columns)


def _project_editor_rows(values: list[dict]) -> pd.DataFrame:
    columns = ["name", "details", "technologies"]
    rows = [{
        "name": str(item.get("name", "")).strip(),
        "details": str(item.get("details", "")).strip(),
        "technologies": str(item.get("technologies", "")).strip(),
    } for item in values]
    return pd.DataFrame(rows, columns=columns)


def _editor_rows_to_experience(frame: pd.DataFrame) -> list[dict]:
    rows = []
    for item in frame.fillna("").to_dict("records"):
        row = {
            "job_title": str(item.get("Job title", "")).strip(),
            "company": str(item.get("Company", "")).strip(),
            "dates": str(item.get("Dates", "")).strip(),
            "responsibilities": [line.strip() for line in str(item.get("Responsibilities", "")).splitlines() if line.strip()],
        }
        if row["job_title"] or row["company"] or row["dates"] or row["responsibilities"]:
            rows.append(row)
    return rows


def _resume_parsing_section() -> None:
    st.divider()
    st.subheader("Parse a saved resume locally")
    st.caption("PDF and DOCX text extraction runs on this computer. No resume text is sent to an external service.")

    available = []
    for record in list_resume_uploads():
        if Path(record["stored_name"]).suffix.casefold() not in {".pdf", ".docx"}:
            continue
        candidate = (RESUME_DIR / record["stored_name"]).resolve()
        if candidate.parent == RESUME_DIR.resolve() and candidate.is_file():
            available.append(record)
    if not available:
        st.info("Save a PDF or DOCX resume above before parsing it.")
        return

    selected = st.selectbox(
        "Saved resume to parse",
        available,
        format_func=lambda item: f"{item['original_name']} · {_format_file_size(item['size_bytes'])}",
        key="resume_parse_file_choice",
    )
    if st.button("Parse selected resume locally", key="parse_saved_resume", type="secondary"):
        try:
            path = (RESUME_DIR / selected["stored_name"]).resolve()
            if path.parent != RESUME_DIR.resolve():
                raise resume_parser.PDFResumeError("The selected file is outside the resumes folder.")
            if path.suffix.casefold() == ".pdf":
                extracted = resume_parser.parse_saved_pdf(path)
            elif path.suffix.casefold() == ".docx":
                extracted = resume_parser.parse_saved_docx(path)
            else:
                raise ValueError("Choose a saved PDF or DOCX resume.")
            reviews = st.session_state.setdefault("resume_parse_reviews", {})
            reviews[str(selected["id"])] = extracted
            for suffix in (
                "full_name", "email", "phone", "summary", "target_roles", "technical_skills",
                "experience", "education", "achievements", "certifications",
                "additional_information", "projects", "replace_existing",
            ):
                st.session_state.pop(f"resume_review_{selected['id']}_{suffix}", None)
            st.success(f"Extracted {extracted['character_count']:,} characters locally. Review every field below.")
        except (resume_parser.PDFResumeError, resume_parser.DOCXResumeError, ValueError) as error:
            st.error(str(error))

    reviews = st.session_state.get("resume_parse_reviews", {})
    extracted = reviews.get(str(selected["id"]))
    if extracted is None:
        return
    if extracted.get("parser_version") != resume_parser.PARSER_VERSION:
        st.warning("This review was created by an older parser version. Click “Parse selected resume locally” above to refresh it before reviewing.")
        return

    st.markdown("#### Extracted information · editable review")
    st.caption("Source: local document extraction. Nothing is saved to your profile until you confirm below. Unclear fields are left blank or kept as source text.")
    with st.form(f"resume_review_form_{selected['id']}"):
        prefix = f"resume_review_{selected['id']}_"
        full_name = st.text_input("Full name", extracted.get("full_name", ""), key=f"{prefix}full_name")
        email = st.text_input("Email", extracted.get("email", ""), key=f"{prefix}email")
        phone = st.text_input("Phone", extracted.get("phone", ""), key=f"{prefix}phone")
        summary = st.text_area("Professional summary", extracted.get("professional_summary", ""), height=110, key=f"{prefix}summary")
        roles_text = st.text_area("Target job roles · only explicitly labeled roles", "\n".join(extracted.get("target_job_roles", [])), height=70, key=f"{prefix}target_roles")
        skills_text = st.text_area("Technical skills and tools · from a skills section", "\n".join(extracted.get("technical_skills", [])), height=90, key=f"{prefix}technical_skills")
        experience_frame = st.data_editor(
            _experience_editor_rows(extracted.get("work_experience", [])),
           num_rows="dynamic", hide_index=True, width="stretch", row_height=88,
            key=f"{prefix}experience",
            column_config={"Responsibilities": st.column_config.TextColumn("Responsibilities", width="large")},
        )
        education_text = st.text_area("Education · one item per line", "\n".join(extracted.get("education", [])), height=75, key=f"{prefix}education")
        achievements_text = st.text_area("Achievements · one item per line", "\n".join(extracted.get("achievements", [])), height=85, key=f"{prefix}achievements")
        certification_text = st.text_area("Certifications · one item per line", "\n".join(extracted.get("certifications", [])), height=75, key=f"{prefix}certifications")
        additional_text = st.text_area("Additional information · one item per line", "\n".join(extracted.get("additional_information", [])), height=75, key=f"{prefix}additional_information")
        projects_frame = st.data_editor(
            _project_editor_rows(extracted.get("projects", [])),
            num_rows="dynamic", hide_index=True, width="stretch", row_height=88,
            key=f"{prefix}projects",
            column_config={
                "name": st.column_config.TextColumn("Project", width="medium"),
                "details": st.column_config.TextColumn("Details", width="large"),
                "technologies": st.column_config.TextColumn("Technologies as written", width="medium"),
            },
        )
        replace_existing = st.checkbox(
            "Replace existing manual name, email, skills, or target roles with these reviewed values",
            value=False, key=f"{prefix}replace_existing",
            help="When unchecked, existing profile values are preserved; reviewed values fill only fields that are blank.",
        )
        confirmed = st.form_submit_button("Confirm and save reviewed details", type="primary")

    if confirmed:
        split_lines = lambda value: [line.strip() for line in value.splitlines() if line.strip()]
        details = {
            "full_name": full_name,
            "email": email,
            "phone": phone,
            "professional_summary": summary,
            "work_experience": _editor_rows_to_experience(experience_frame),
            "technical_skills": split_lines(skills_text),
            "education": split_lines(education_text),
            "achievements": split_lines(achievements_text),
            "certifications": split_lines(certification_text),
            "additional_information": split_lines(additional_text),
            "projects": [row for row in projects_frame.fillna("").to_dict("records") if any(str(value).strip() for value in row.values())],
            "target_job_roles": split_lines(roles_text),
        }
        save_reviewed_resume_details(details, selected["id"], replace_existing=replace_existing)
        st.success("Reviewed resume details saved locally. Existing manual profile values were preserved unless you chose to replace them.")

    saved_details = get_resume_profile_details()
    if saved_details:
        with st.expander("Previously confirmed structured resume details"):
            st.caption("Source: reviewed local resume extraction. Manual profile values are stored separately.")
            st.json(saved_details["details"])


def _filters(key: str) -> dict[str, str]:
    a, b, c, d = st.columns([1.4, 1.2, 1, 1])
    with a: query = st.text_input("Search roles or skills", key=f"{key}_query", placeholder="e.g. Python, analyst", bind="query-params")
    with b: location = st.text_input("Location", key=f"{key}_location", placeholder="Any location", bind="query-params")
    with c: mode = st.selectbox("Work mode", ["All", "Remote", "Hybrid", "On-site", "Not specified"], key=f"{key}_mode")
    with d: kind = st.selectbox("Employment", ["All", "Full-time", "Contract", "Part-time", "Internship", "Not specified"], key=f"{key}_kind")
    return {"query": query, "location": location, "work_mode": mode, "employment_type": kind}


def _experience_years(value: str) -> str:
    words = "one|two|three|four|five|six|seven|eight|nine|ten"
    pattern = re.compile(
        rf"\b(?:(?:at least|minimum(?: of)?|min\.?)\s+)?(?:\d+(?:\.\d+)?(?:\s*(?:-|–|to)\s*\d+(?:\.\d+)?)?|{words})\s*\+?\s*years?(?:\s+of\s+(?:relevant\s+|professional\s+|work\s+)?experience)?\b",
        re.IGNORECASE,
    )
    match = pattern.search(str(value or ""))
    return match.group(0).strip() if match else ""


def _experience_summary(value: str, description: str = "") -> str:
    text = str(value or "").strip()
    lowered = text.casefold()
    level = ""
    for markers, label in (
        (("intern",), "Internship"),
        (("entry", "junior", "fresher"), "Entry level"),
        (("mid",), "Mid-level"),
        (("senior",), "Senior level"),
        (("staff",), "Staff level"),
        (("director",), "Director level"),
        (("executive",), "Executive level"),
        (("lead",), "Lead level"),
    ):
        if any(marker in lowered for marker in markers):
            level = label
            break

    years = _experience_years(text)
    if not years and description:
        requirement_text = " ".join(_description_sections(description)[1])
        years = _experience_years(requirement_text or description)
    if level and years:
        return f"Experience level: {level} · Required: {years}"
    if level:
        return f"Experience level: {level} · Years not specified · check source requirements"
    if years:
        return f"Required experience: {years} · Level not specified by employer"
    return "Employer did not specify experience requirements · check source listing"


def _posting_freshness_label(job: dict, *, now: datetime | None = None) -> str:
    """Describe source posting dates without treating feed observation as freshness."""
    if job.get("is_demo"):
        return ""

    raw_posted = str(job.get("posted_at") or "").strip()
    raw_updated = str(job.get("last_updated_at") or "").strip()
    if not raw_posted:
        if raw_updated:
            return f"Posting date unavailable · source updated {raw_updated[:10]} · confirm still open"
        return "Posting date unavailable · check source for current status"

    try:
        posted = datetime.fromisoformat(raw_posted.replace("Z", "+00:00"))
        if posted.tzinfo is None:
            posted = posted.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        age_hours = max(0, int((current - posted).total_seconds() // 3600))
        age_days = max(0, (current.date() - posted.date()).days)
        if len(raw_posted) == 10:
            label = f"Posted {posted.date().isoformat()}"
        elif age_hours < 24:
            label = "Posted under 1h ago" if age_hours < 1 else f"Posted {age_hours}h ago"
        else:
            label = f"Posted {age_days} day{'s' if age_days != 1 else ''} ago"
        if age_days > 7:
            label += " · older than 7 days; confirm still open"
        return label
    except (ValueError, TypeError, OverflowError):
        if raw_updated:
            return f"Posting date unavailable · source updated {raw_updated[:10]} · confirm still open"
        return "Posting date unavailable · check source for current status"

_DESCRIPTION_HEADINGS = {
    "about": (
        "About the role", "Job summary", "Role overview", "Overview",
        "The role", "Get to Know the Team", "Get to Know the Role",
    ),
    "responsibilities": (
        "Responsibilities", "Key responsibilities", "What you will do",
        "What you'll do", "The Critical Tasks You Will Perform",
    ),
    "requirements": (
        "Qualifications", "Requirements", "Minimum requirements",
        "Required qualifications", "Required skills", "Essential skills",
        "What Essential Skills You Will Need", "What you'll bring",
        "What you will bring", "Your profile", "Your skills and experience",
        "Experience and qualifications", "Experience", "Minimum qualifications", "What you will need", "Who you are",
    ),
    "additional": ("Benefits", "Compensation", "What we offer", "Perks", "Life at"),
}


def _description_bullets(value: str) -> list[str]:
    text = re.sub(r"\s+", " ", str(value or "")).strip(" .;,:-–")
    if not text:
        return []
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])|\s*[•▪]\s*", text)
    return [part.strip(" •▪; ") for part in parts if part.strip(" •▪; ")]


def _markdown_bullets(items: list[str]) -> str:
    """Format description items as separate, safely escaped Markdown bullets."""
    return "\n".join(f"- {escape(item)}" for item in items if str(item).strip())


def _match_component_values(breakdown: dict) -> list[tuple[str, str, bool]]:
    """Return display-ready match components while preserving unknown values."""
    components = (
        ("Skills", "skills"),
        ("Role relevance", "role"),
        ("Experience", "experience"),
        ("Location", "location"),
    )
    return [
        (label, f"{breakdown[key]}%" if breakdown.get(key) is not None else "—", breakdown.get(key) is not None)
        for label, key in components
    ]


def _description_sections(value: str) -> tuple[list[str], list[str], list[str]]:
    text = re.sub(r"\s+", " ", str(value or "").replace("\xa0", " ")).strip()
    if not text:
        return [], [], []
    heading_to_section = {
        heading.casefold(): section
        for section, headings in _DESCRIPTION_HEADINGS.items()
        for heading in headings
    }
    headings = sorted(heading_to_section, key=len, reverse=True)
    pattern = re.compile(
        r"(?<![A-Za-z])(" + "|".join(re.escape(heading) for heading in headings) + r")(?![A-Za-z])",
        re.IGNORECASE,
    )
    matches = [match for match in pattern.finditer(text) if match.group(0)[0].isupper()]
    if not matches:
        return _description_bullets(text), [], []

    grouped = {"about": [], "requirements": [], "additional": []}
    prefix = text[:matches[0].start()].strip()
    if prefix:
        grouped["about"].extend(_description_bullets(prefix))
    for index, match in enumerate(matches):
        next_start = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        section = heading_to_section[match.group(0).casefold()]
        content = text[match.end():next_start].strip()
        bullets = _description_bullets(content)
        target = "about" if section == "responsibilities" else section
        grouped[target].extend(bullets)
    return grouped["about"], grouped["requirements"], grouped["additional"]


def _job_card(job: dict, index: int, *, show_score: bool = False, profile: dict | None = None, resume_details: dict | None = None) -> None:
    title = escape(str(job.get("title") or "Untitled role"))
    company = escape(str(job.get("company") or "Unknown employer"))
    location = escape(str(job.get("location") or "Location not specified"))
    work_mode = escape(str(job.get("work_mode") or "Work mode not specified"))
    status = str(job.get("application_status") or "Not tracked")
    source = str(job.get("source") or "")
    skills = [str(skill).strip() for skill in job.get("skills", []) if str(skill).strip()]
    salary = str(job.get("salary") or "").strip()

    trial_active = PUBLIC_DEMO_MODE and bool(st.session_state.get("public_trial_profile"))
    posting_label = _posting_freshness_label(job)

    about_bullets, requirement_bullets, additional_bullets = _description_sections(job.get("description", ""))
    matched_skills = ", ".join(job.get("matching_skills", [])[:6])
    missing_skills = ", ".join(job.get("missing_skills", [])[:6])
    experience = _experience_summary(job.get("experience", ""), job.get("description", ""))

    with st.container(border=True):
        st.markdown(f"### {title}")
        st.markdown(f"**{company}** | {location} | {work_mode}")

        if job.get("is_demo"):
            st.badge("DEMO · fictional", color="orange")

        meta = []
        if salary:
            meta.append("💰 " + escape(salary))
        if posting_label:
            meta.append("🕒 " + escape(posting_label))
        last_seen = str(job.get("last_seen_at") or "").strip()
        if last_seen and not job.get("is_demo"):
            meta.append("Feed observed " + escape(last_seen[:10]))
        if meta:
            st.caption("  ·  ".join(meta))

        if source:
            st.caption("Source: " + escape(source))

        if show_score:
            st.caption("Match components")
            component_columns = st.columns(5)
            insufficient_evidence = (
                not PUBLIC_DEMO_MODE
                and not job.get("is_demo")
                and job.get("match_information_status") == "insufficient"
            )
            with component_columns[0]:
                if insufficient_evidence:
                    st.markdown(
                        """
                        <div style="background: #ffffff; border: 1px solid rgba(128,128,128,0.25);
                                    border-radius: 0.5rem;
                                    padding: 1rem;
                                    min-height: 120px;
                                    box-sizing: border-box;">
                            <div style="font-size: 0.85rem; color: var(--text-color);
                                        opacity: 0.75; margin-bottom: 0.65rem;">
                                Resume match
                            </div>
                            <div style="font-size: 1.15rem; font-weight: 500;
                                        line-height: 1.35; overflow-wrap: anywhere;">
                                Insufficient info
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                else:
                    match_label = "Trial profile match" if trial_active else "Sample profile match" if PUBLIC_DEMO_MODE else "Resume match"
                    st.metric(match_label, f"{job.get('match_score', 0)}%", height=120)
            component_values = _match_component_values(job.get("score_breakdown", {}))
            for column, (label, value, _is_scored) in zip(component_columns[1:], component_values):
                with column:
                    st.metric(label, value, height=120)
            if insufficient_evidence:
                st.caption("No recognized job skills or experience requirement is available; this listing cannot be reliably scored.")
            if any(not is_scored for _, _, is_scored in component_values):
                st.caption("— means there is not enough job or profile information to score that component.")

        if skills:
            st.markdown("**Key skills**")
            st.markdown("  ".join(f"`{escape(skill)}`" for skill in skills[:10]))

        st.caption(experience)

        with st.expander("View job description, requirements and trial profile fit" if trial_active else "View job description, requirements and sample profile fit" if PUBLIC_DEMO_MODE else "View job description, requirements and resume fit"):
            st.markdown("**About the role**")
            if about_bullets:
                st.markdown(_markdown_bullets(about_bullets))
            else:
                st.caption("The employer did not provide an overview or responsibilities section.")

            st.markdown("**Role qualifications and requirements**")
            if requirement_bullets:
                st.markdown(_markdown_bullets(requirement_bullets))
            else:
                st.caption("The employer did not label a separate qualifications or requirements section.")

            if additional_bullets:
                st.markdown("**Additional details**")
                st.markdown(_markdown_bullets(additional_bullets))

            if show_score:
                st.caption("The component scores above use available evidence. Overall fit is a local estimate, not a hiring prediction.")
                st.markdown("**Trial profile evidence**" if trial_active else "**Fictional profile evidence**" if PUBLIC_DEMO_MODE else "**Resume evidence**")
                if matched_skills:
                    st.write(matched_skills)
                elif trial_active:
                    st.write("No listed requirement matched your trial profile.")
                elif PUBLIC_DEMO_MODE:
                    st.write("No listed requirement matched the fictional sample profile.")
                else:
                    st.write("No listed requirement was found in the saved resume.")
                if missing_skills:
                    st.markdown("**Potential skill gaps**")
                    st.write(missing_skills)

        if profile is not None or resume_details is not None:
            with st.expander("Skill Gap Analysis", expanded=False):
                analysis = analyze_job_skill_gaps(
                    job,
                    resume_details=resume_details or {},
                    profile=profile or {},
                )
                st.caption(
                    "This analysis is separate from the match score. "
                    "Not detected means the skill was not found in the available evidence; "
                    "it does not mean you lack the skill."
                )

                if PUBLIC_DEMO_MODE:
                    st.markdown("**Profile criteria comparison**")
                    listed = [
                        item["skill"] for item in analysis["requirements"]
                        if item["profile_listed"]
                    ]
                    if listed:
                        st.write(", ".join(listed))
                    else:
                        st.caption("No identified job skills match the skills listed in this trial or sample profile.")

                    for priority, label in (
                        ("Required", "Required skills"),
                        ("Preferred", "Preferred skills"),
                        ("Unclassified", "Skills with no clear priority"),
                    ):
                        items = [
                            item["skill"] for item in analysis["requirements"]
                            if item["priority"] == priority
                        ]
                        st.markdown(f"**{label}**")
                        st.write(", ".join(items) if items else "None identified")

                    st.caption("Trial-profile criteria are not verified resume evidence.")
                else:
                    st.metric(
                        "Required-skill resume coverage",
                        analysis["coverage_label"],
                        help="Only skills detected in confirmed resume details count as covered. Unclear evidence is not counted.",
                    )
                    st.caption(
                        f"{analysis['required_detected']} of "
                        f"{analysis['required_count']} identified required skills detected in confirmed resume details."
                    )

                    for priority, label in (
                        ("Required", "Required skills"),
                        ("Preferred", "Preferred skills"),
                        ("Unclassified", "Skills with no clear priority"),
                    ):
                        items = [
                            item for item in analysis["requirements"]
                            if item["priority"] == priority
                        ]
                        st.markdown(f"**{label}**")
                        if not items:
                            st.caption("None identified.")
                            continue

                        for item in items:
                            status_label = (
                                f" ? {item['resume_status']}"
                                if priority == "Required" else ""
                            )
                            st.write(f"- {item['skill']}{status_label}")

                    if analysis["unclear_required"]:
                        st.caption(
                            "Unclear evidence needs manual review and is not counted as detected."
                        )

        left, mid, right = st.columns([1, 1.3, 2.2])
        with left:
            if PUBLIC_DEMO_MODE:
                st.button("Save disabled", key=f"save_{job['id']}_{index}", disabled=True)
            elif st.button("Saved" if job.get("saved_at") else "Save", key=f"save_{job['id']}_{index}"):
                toggle_saved(job["id"])
                st.rerun()
        with mid:
            status_options = ["Not tracked", *APPLICATION_STATUSES]
            selected = st.selectbox(
                "Status",
                status_options,
                index=status_options.index(status) if status in status_options else 0,
                key=f"status_{job['id']}_{index}",
                label_visibility="collapsed",
                disabled=PUBLIC_DEMO_MODE,
            )
            if selected != status and not PUBLIC_DEMO_MODE:
                if selected == "Not tracked":
                    selected = "Interested"
                update_application(
                    job["id"],
                    selected,
                    date.today().isoformat() if selected == "Applied" else job.get("applied_date"),
                    job.get("application_notes", ""),
                )
                st.rerun()
        with right:
            if job.get("url"):
                st.link_button("Open source listing / application", job["url"], width="stretch")
            elif job.get("is_demo"):
                st.caption("Demo record · no live listing or application link")
            else:
                st.caption("Source link unavailable · check the employer’s careers page before relying on this listing.")

def _posted_within(job: dict, days: int) -> bool:
    raw = str(job.get("posted_at") or "").strip()
    if not raw:
        return False
    try:
        posted = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if posted.tzinfo is None:
            posted = posted.replace(tzinfo=timezone.utc)
        now = datetime.now(timezone.utc)
        # A date-only posting is exact to the calendar date, but not to the hour.
        # It may count for today's 24-hour window, never as a fabricated age.
        if len(raw) == 10:
            if days == 1:
                return posted.date() == now.date()
            return (now.date() - timedelta(days=days)) <= posted.date() <= now.date()
        return now - timedelta(days=days) <= posted <= now
    except (TypeError, ValueError):
        return False


def _outside_posting_window(jobs: list[dict], days: int) -> list[dict]:
    """Return live listings outside the verified posting window, excluding fictional demos."""
    return [job for job in jobs if not job.get("is_demo") and not _posted_within(job, days)]


def _render_job_search_links(query: str, location: str) -> None:
    search_query = quote_plus(query)
    search_location = quote_plus(location)
    st.subheader("Priority 1 · posted within 24 hours")
    st.caption("Start with the newest roles. These searches sort by date where the site supports it.")
    columns = st.columns(5)
    urls_24h = [
        f"https://www.linkedin.com/jobs/search/?keywords={search_query}&location={search_location}&f_TPR=r86400&sortBy=DD",
        f"https://www.naukri.com/job-search?keyword={search_query}&location={search_location}&jobAge=1",
        f"https://in.indeed.com/jobs?q={search_query}&l={search_location}&fromage=1&sort=date",
        f"https://www.glassdoor.co.in/Job/jobs.htm?sc.keyword={search_query}&locKeyword={search_location}&fromAge=1",
        f"https://www.google.com/search?q={quote_plus(query + ' jobs in ' + location)}&ibp=htl;jobs&htichips=date_posted:today",
    ]
    for index, (col, label, url) in enumerate(zip(columns, ["LinkedIn · 24h", "Naukri · 24h", "Indeed · 24h", "Glassdoor · 24h", "Google Jobs · today"], urls_24h)):
        with col:
            st.link_button(label, url, width="stretch", key=f"job_search_24h_{index}_{search_query}_{search_location}")

    st.subheader("Fallback · posted within 7 days")
    st.caption("Use this wider window only if the 24-hour search has too few suitable roles.")
    columns = st.columns(5)
    urls_7d = [
        f"https://www.linkedin.com/jobs/search/?keywords={search_query}&location={search_location}&f_TPR=r604800&sortBy=DD",
        f"https://www.naukri.com/job-search?keyword={search_query}&location={search_location}&jobAge=7",
        f"https://in.indeed.com/jobs?q={search_query}&l={search_location}&fromage=7&sort=date",
        f"https://www.glassdoor.co.in/Job/jobs.htm?sc.keyword={search_query}&locKeyword={search_location}&fromAge=7",
        f"https://www.google.com/search?q={quote_plus(query + ' jobs in ' + location)}&ibp=htl;jobs&htichips=date_posted:week",
    ]
    for index, (col, label, url) in enumerate(zip(columns, ["LinkedIn · 7d", "Naukri · 7d", "Indeed · 7d", "Glassdoor · 7d", "Google Jobs · week"], urls_7d)):
        with col:
            st.link_button(label, url, width="stretch", key=f"job_search_7d_{index}_{search_query}_{search_location}")


def _set_posting_window(widget_key: str, value: str) -> None:
    st.session_state[widget_key] = value


def _clear_search_query(widget_key: str) -> None:
    st.session_state[widget_key] = ""




def _page_items(items: list[dict], requested_page: int, page_size: int = 20) -> tuple[list[dict], int, int]:
    """Return one bounded page and clamp stale page selections after filters change."""
    if page_size < 1:
        raise ValueError("page_size must be at least 1")
    page_count = max(1, (len(items) + page_size - 1) // page_size)
    try:
        page_number = int(requested_page)
    except (TypeError, ValueError):
        page_number = 1
    page_number = min(max(page_number, 1), page_count)
    start = (page_number - 1) * page_size
    return items[start:start + page_size], page_number, page_count


def _set_result_page(page_key: str, page_number: int) -> None:
    st.session_state[page_key] = max(1, int(page_number))


def _render_jobs(title: str, kicker: str, description: str, *, saved: bool = False, matched: bool = False) -> None:
    _heading(kicker, title, description)
    filter_key = "saved" if saved else "matched" if matched else "find"
    filters = _filters(filter_key)
    if not saved and filters.get("query", "").strip():
        st.caption("The text search narrows the visible list. Clear it to review all roles from your profile.")
        st.button(
            "Show all profile role matches",
            key=f"clear_profile_query_{filter_key}",
            on_click=_clear_search_query,
            args=(f"{filter_key}_query",),
        )
    if PUBLIC_DEMO_MODE:
        profile = st.session_state.get("public_trial_profile") or get_profile()
        resume_details = {}
    else:
        profile = get_profile()
        resume_data = get_resume_profile_details()
        resume_details = resume_data.get("details", {}) if resume_data else {}
    profile_roles = _profile_role_queries(profile, resume_details)
    query = filters.get("query", "").strip() or " OR ".join(f'"{role}"' for role in profile_roles)
    location = filters.get("location", "").strip() or "Bengaluru"
    _render_job_search_links(query, location)

    manual_query = filters.get("query", "").strip()
    api_terms = list(profile_roles)
    if not PUBLIC_DEMO_MODE and manual_query and not any(manual_query.casefold() in role.casefold() for role in profile_roles):
        api_terms.insert(0, manual_query)
    api_query = " OR ".join(api_terms)
    api_city = "Bangalore" if PUBLIC_DEMO_MODE or location.casefold() == "bengaluru" else location
    if PUBLIC_DEMO_MODE:
        st.info("Live search checks approved public feeds using your trial criteria." if st.session_state.get("public_trial_profile") else "Live search checks approved public feeds using the fictional sample profile.")
        st.caption("Results and trial criteria stay in this browser session. Public-feed responses are cached in server memory for five minutes. No profile or activity data is saved.")
    else:
        st.caption("Fetch uses read-only public job feeds only. Coverage depends on those feeds and cannot guarantee every vacancy. It does not access or change LinkedIn or send your resume. YubHub and Remote OK feed jobs keep source credit and direct links. Himalayas listings link to the source and use its provided application link. Remote listings must explicitly allow India or identify an Indian location. Onsite and hybrid listings are limited to Bengaluru/Bangalore. APAC, Asia, and worldwide labels alone do not qualify. LinkedIn, Naukri, Indeed, Glassdoor, and Google Jobs remain external searches. An optional user-provided LinkedIn alert RSS/Atom feed can be read if configured; no LinkedIn sign-in or account changes are performed.")
    if st.button("Fetch live jobs", key="fetch_live_company_jobs", type="primary", disabled=PUBLIC_DEMO_MODE and saved):
        with st.spinner("Checking employer boards and public job feeds..."):
            source_errors = {}
            import_result = {"inserted": 0, "updated": 0, "skipped": 0}
            if PUBLIC_DEMO_MODE:
                fetched = _cached_public_demo_fetch(api_query, api_city)
                source_jobs = fetched["source_jobs"]
                source_errors.update(fetched["errors"])
            else:
                company_result = {"jobs_by_source": {}, "errors": {}}
                try:
                    company_result = company_boards.fetch_company_jobs_detailed()
                    source_errors.update(company_result.get("errors", {}))
                except Exception as exc:
                    source_errors["Company career feeds"] = str(exc)

                try:
                    public_result = fetch_public_jobs(api_query, api_city)
                except Exception as exc:
                    public_result = {
                        "Youth4work": [], "Jobicy": [], "Remote OK": [],
                        "Himalayas": [], "YubHub": [], "errors": {"Public feeds": str(exc)}
                    }
                source_errors.update(public_result.get("errors", {}))
                source_jobs = {
                    **company_result.get("jobs_by_source", {}),
                    "Youth4work": public_result.get("Youth4work", []),
                    "Jobicy": public_result.get("Jobicy", []),
                    "Remote OK": public_result.get("Remote OK", []),
                    "Himalayas": public_result.get("Himalayas", []),
                    "YubHub": public_result.get("YubHub", []),
                }

                if LINKEDIN_ALERTS_FEED_URL:
                    try:
                        linkedin_jobs = LinkedInAlertsAdapter(
                            LINKEDIN_ALERTS_FEED_URL
                        ).fetch_jobs(api_query, api_city)
                        source_jobs["LinkedIn job alerts"] = linkedin_jobs
                    except Exception as exc:
                        source_errors["LinkedIn job alerts"] = str(exc)

            all_jobs = [job for source_list in source_jobs.values() for job in source_list]
            eligible_jobs = [job for job in all_jobs if _job_location_eligible(job)]
            rejected_count = len(all_jobs) - len(eligible_jobs)

            if PUBLIC_DEMO_MODE:
                _store_live_fetch_results(
                    eligible_jobs, (api_query.casefold(), api_city.casefold()), public_demo=True
                )
            elif eligible_jobs:
                try:
                    import_result = import_live_jobs(eligible_jobs)
                except Exception as exc:
                    source_errors["Database import"] = str(exc)

            st.subheader("Live fetch results")
            st.caption(
                f"Received {len(all_jobs)} listings · "
                f"{len(eligible_jobs)} eligible for your India/Bengaluru search · "
                f"{rejected_count} excluded by location eligibility."
            )

            source_rows = [
                {
                    "Source": name,
                    "Fetched": len(items),
                    "Eligible": sum(
                        1 for job in items if _job_location_eligible(job)
                    ),
                    "Excluded": sum(
                        1 for job in items if not _job_location_eligible(job)
                    ),
                }
                for name, items in source_jobs.items()
            ]
            st.table(pd.DataFrame(source_rows))

            if PUBLIC_DEMO_MODE:
                st.info("Eligible live listings are available to this browser session only. No listing or visitor activity was saved.")
            else:
                st.markdown(
                    f"""
                    <div style="background:#F3EEFF;color:#1F2937;
                    border:1px solid #C4B5FD;border-radius:8px;
                    padding:14px 16px;margin:10px 0;font-weight:600;">
                        Database import:
                        {import_result['inserted']} added |
                        {import_result['updated']} updated |
                        {import_result['skipped']} unchanged or skipped.
                    </div>
                    """,
                    unsafe_allow_html=True,
                )

            for source_name, error in source_errors.items():
                st.warning(f"{source_name} could not be refreshed: {error}")

    if not PUBLIC_DEMO_MODE and not saved and not matched:
        st.caption(
            "Gmail sync is manual and uses Google's read-only mailbox permission. "
            "This app searches LinkedIn job-alert sender addresses only; "
            "it does not send, delete, or modify emails."
        )
        if st.button(
            "Sync LinkedIn Alerts",
            key="sync_linkedin_gmail_alerts",
            type="secondary",
        ):
            with st.spinner("Reading LinkedIn job-alert emails from Gmail..."):
                try:
                    gmail_jobs = GmailLinkedInAlertsAdapter().fetch_jobs(
                        query=api_query,
                        location=api_city,
                    )
                    eligible_jobs = [
                        job for job in gmail_jobs
                        if _job_location_eligible(job)
                    ]
                    rejected_count = len(gmail_jobs) - len(eligible_jobs)

                    import_result = {
                        "inserted": 0,
                        "updated": 0,
                        "skipped": 0,
                    }
                    if eligible_jobs:
                        import_result = import_live_jobs(eligible_jobs)

                    st.success(
                        f"Gmail sync complete: {len(gmail_jobs)} jobs found, "
                        f"{len(eligible_jobs)} eligible for India/Bengaluru, "
                        f"{rejected_count} excluded by location. "
                        f"{import_result['inserted']} added, "
                        f"{import_result['updated']} updated, "
                        f"{import_result['skipped']} unchanged or skipped."
                    )
                    if not gmail_jobs:
                        st.info(
                            "No matching LinkedIn job-alert emails or job listings were found."
                        )
                except Exception as exc:
                    st.error(f"Gmail sync failed: {exc}")

    if saved:
        freshness = "Any posting date"
    else:
        freshness_options = ["Last 24 hours · priority", "Last 7 days · fallback", "Any posting date"]
        freshness_key = "matched_freshness" if matched else "find_freshness_v2"
        freshness = st.selectbox(
            "Posting window",
            freshness_options,
            index=2 if (matched or PUBLIC_DEMO_MODE) else 1,
            key=freshness_key,
        )
    sort_order = st.selectbox(
        "Sort results",
        ["Best match", "Newest verified posting", "Recently seen in feed"],
        key=f"{('saved' if saved else 'matched' if matched else 'find')}_sort_v1",
        help="Verified posting order uses only the employer/source posting date. Feed observation shows when JobHunter last received the listing and is not a posting date.",
    )
    fit_only = (
        st.checkbox(
            "Only show close matches to my background",
            value=False,
            key="matched_fit_only_v1" if matched else "find_fit_only_v4",
        )
        if not saved else False
    )
    experience_filter = (
        st.checkbox(
            "Hide roles requiring more experience than my profile",
            value=bool(profile.get("experience_level")),
            key=f"{('matched' if matched else 'find')}_experience_fit_v1",
            help="Uses explicit experience requirements from the feed or description. Roles with unclear requirements remain visible.",
        )
        if not saved else False
    )
    st.divider()

    # Combine the bundled demo records with only this visitor's in-memory public results.
    base_jobs = [job for job in list_jobs(**filters, saved_only=saved) if _job_location_eligible(job)]
    if PUBLIC_DEMO_MODE and not saved:
        signature = (api_query.casefold(), api_city.casefold())
        if st.session_state.get("public_live_signature") == signature:
            session_jobs = [
                job for job in st.session_state.get("public_live_jobs", [])
                if _public_job_matches_filters(job, filters)
            ]
            base_jobs.extend(session_jobs)
            if session_jobs:
                st.caption(f"{len(session_jobs)} eligible live listing(s) are stored only in this session.")
    jobs = base_jobs
    if freshness == "Last 24 hours · priority": jobs = [job for job in jobs if _posted_within(job, 1)]
    elif freshness == "Last 7 days · fallback": jobs = [job for job in jobs if _posted_within(job, 7)]
    jobs = matching_scoring.rank_jobs(jobs, profile, resume_details)
    jobs = matching_sorting.sort_jobs(jobs, sort_order)
    if experience_filter:
        jobs = [job for job in jobs if job.get("experience_fit") is not False]
    unfiltered_count = len(jobs)
    if fit_only: jobs = [job for job in jobs if job.get("background_fit")]
    if fit_only and len(jobs) < unfiltered_count:
        st.caption(f"Showing {len(jobs)} close matches out of {unfiltered_count} listings in this window. Turn off the close-match filter to review every {"profile" if PUBLIC_DEMO_MODE else "resume"} score. Posting age uses the employer’s published date; import time is not treated as posting time.")
    else:
        st.caption(f"{len(jobs)} listings in this window. Posting age uses the employer’s published date; import time is not treated as posting time.")
    if PUBLIC_DEMO_MODE and st.session_state.get("public_trial_profile"):
        st.caption("Trial profile scores compare recognized requirements with the criteria you entered; they are estimates, not hiring predictions.")
    elif PUBLIC_DEMO_MODE:
        st.caption("Sample profile scores compare recognized requirements with the fictional profile; they are estimates, not hiring predictions.")
    else:
        st.caption("Resume match % compares recognized job requirements with your saved resume. Check the evidence and potential gaps shown on each card; this is a fit estimate, not a hiring prediction. Feed-observed dates indicate when JobHunter received a listing, not when the employer posted it.")
    if not saved and not matched and freshness == "Last 7 days · fallback":
        outside_window = list(base_jobs)
        outside_window = matching_scoring.rank_jobs(_outside_posting_window(outside_window, 7), profile, resume_details)
        if experience_filter:
            outside_window = [job for job in outside_window if job.get("experience_fit") is not False]
        if fit_only:
            outside_window = [job for job in outside_window if job.get("background_fit")]
        if outside_window:
            st.button(
                f"Show all posting dates (includes {len(outside_window)} outside the 7-day window)",
                key="older_any_find_freshness",
                on_click=_set_posting_window,
                args=("find_freshness_v2", "Any posting date"),
            )
            st.caption("The broader list can include older postings or listings without a verified date. Confirm each role is still open on its source page.")
    if not saved and not matched and freshness == "Last 24 hours · priority" and len(jobs) < 5:
        fallback_jobs = [job for job in base_jobs if _posted_within(job, 7)]
        fallback_jobs = matching_scoring.rank_jobs(fallback_jobs, profile, resume_details)
        if experience_filter:
            fallback_jobs = [job for job in fallback_jobs if job.get("experience_fit") is not False]
        if fit_only:
            fallback_jobs = [job for job in fallback_jobs if job.get("background_fit")]
        window_key = "find_freshness_v2"
        fallback_label = f"Show 7-day fallback ({len(fallback_jobs)} listing(s))" if fallback_jobs else "Check the 7-day fallback"
        st.button(fallback_label, key="fallback_7d_find_freshness", on_click=_set_posting_window, args=(window_key, "Last 7 days · fallback"))

    if jobs:
        st.download_button(
            "Export to Excel",
            jobs_to_xlsx(jobs),
            file_name="jobhunter_jobs.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key=f"export_{title}",
        )

    if not jobs:
        query_label = f" ‘{filters.get('query')}’" if filters.get("query") else ""
        location_label = f" near {filters['location']}" if filters.get("location") else ""
        if freshness == "Last 24 hours · priority":
            st.info(f"No{query_label} listings{location_label} in the connected public feeds with a verified posting date in the last 24 hours.")
            st.caption("The buttons above search broader job boards; those results are not part of the local company-feed list. You can also try the 7-day fallback.")
            fallback = [job for job in base_jobs if _posted_within(job, 7)]
            fallback = matching_scoring.rank_jobs(fallback, profile, resume_details)
            if experience_filter:
                fallback = [job for job in fallback if job.get("experience_fit") is not False]
            if fit_only:
                fallback = [job for job in fallback if job.get("background_fit")]
            window_key = "matched_freshness" if matched else "find_freshness_v2"
            fallback_label = f"Show {len(fallback)} listing(s) from the last 7 days" if fallback else "Check the 7-day fallback"
            if matched: st.button(fallback_label, key=f"fallback_7d_empty_{window_key}", on_click=_set_posting_window, args=(window_key, "Last 7 days · fallback"))
        elif freshness == "Last 7 days · fallback":
            st.info(f"No{query_label} listings{location_label} in the connected public feeds with a verified posting date in the last 7 days.")
            st.caption("Choose ‘Any posting date’ to review older board entries, and open each employer listing to confirm applications are still being accepted. The links above search wider job boards.")
        elif fit_only:
            st.info("No close matches in the selected window. Turn off ‘Only show close matches to my background’ to review every listing with its profile score.")
        elif PUBLIC_DEMO_MODE:
            st.info(f"No sample or fetched listings{query_label}{location_label} match these filters. Use Fetch live jobs to check the approved public feeds.")
        else:
            st.info(f"No local listings{query_label}{location_label} match the selected filters. The local list combines connected feeds; the links above open broader external job-board searches.")
    page_key = f"{('saved' if saved else 'matched' if matched else 'find')}_results_page"
    page_size = 20
    requested_page = st.session_state.get(page_key, 1)
    page_jobs, page_number, page_count = _page_items(jobs, requested_page, page_size)
    if jobs and page_count > 1:
        if page_key in st.session_state and st.session_state[page_key] != page_number:
            st.session_state[page_key] = page_number
        first_result = (page_number - 1) * page_size + 1
        last_result = first_result + len(page_jobs) - 1
        st.caption(f"Showing {first_result}–{last_result} of {len(jobs)} listings.")
    elif jobs:
        st.caption(f"Showing all {len(jobs)} listings.")

    for index, job in enumerate(page_jobs):
        _job_card(job, index, show_score=True, profile=profile, resume_details=resume_details)

    if jobs and page_count > 1:
        st.divider()
        previous_column, page_column, next_column = st.columns([1, 2, 1])
        with previous_column:
            st.button(
                "← Previous",
                key=f"previous_{page_key}",
                width="stretch",
                disabled=page_number <= 1,
                on_click=_set_result_page,
                args=(page_key, page_number - 1),
            )
        with page_column:
            st.markdown(f"**Page {page_number} of {page_count}**")
        with next_column:
            st.button(
                "Next →",
                key=f"next_{page_key}",
                width="stretch",
                disabled=page_number >= page_count,
                on_click=_set_result_page,
                args=(page_key, page_number + 1),
            )



def render_page(page: str) -> None:
    if page == "Dashboard":
        now = datetime.now().astimezone()
        hour = now.hour
        greeting = (
            "Good morning!" if 5 <= hour < 12 else
            "Good afternoon!" if 12 <= hour < 17 else
            "Good evening!" if 17 <= hour < 21 else
            "Welcome back!"
        )

        _heading(
            "YOUR WORKSPACE",
            greeting,
            now.strftime("%A, %d %B %Y"),
        )

        if PUBLIC_DEMO_MODE:
            profile = st.session_state.get("public_trial_profile") or get_profile()
            resume_details = {}
            st.info(
                "Read-only demo workspace. Sample records are fictional; "
                "your trial profile stays in this browser session."
            )
        else:
            profile = get_profile()
            resume_data = get_resume_profile_details()
            resume_details = resume_data.get("details", {}) if resume_data else {}

        all_jobs = list_jobs()
        k = counts()

        st.markdown("### Your activity at a glance")
        metric_cols = st.columns(4)
        metrics = [
            ("Available jobs", k["jobs"]),
            ("Saved roles", k["saved"]),
            ("Applications", k["applications"]),
            ("Interviews", k["interviews"]),
        ]
        for col, (label, value) in zip(metric_cols, metrics):
            col.metric(label, value)

        st.divider()
        st.markdown("### Application pipeline")
        tracked_jobs = list_jobs(tracked_only=True)
        pipeline_cols = st.columns(3)
        for index, status in enumerate(APPLICATION_STATUSES):
            count = sum(
                1 for job in tracked_jobs
                if job.get("application_status") == status
            )
            pipeline_cols[index % 3].metric(status, count)

        st.markdown("### Recommended roles")
        ranked_jobs = matching_scoring.rank_jobs(
            list(all_jobs), profile, resume_details
        )
        if ranked_jobs:
            for index, job in enumerate(ranked_jobs[:3]):
                _job_card(
                    job,
                    index,
                    show_score=True,
                    profile=profile,
                    resume_details=resume_details,
                )
        else:
            st.info("No job records are available yet. Visit Find Jobs to explore listings.")

        st.divider()
        st.markdown("### Recent activity")
        activity = []

        if not PUBLIC_DEMO_MODE:
            for job in all_jobs:
                title = job.get("title") or "Untitled role"
                saved_at = job.get("saved_at")
                applied_date = job.get("applied_date")
                status = job.get("application_status")

                if saved_at:
                    activity.append((str(saved_at), f"Saved role: {title}"))

                if applied_date and status and status != "Interested":
                    activity.append(
                        (str(applied_date), f"{status}: {title}")
                    )

            for upload in list_resume_uploads():
                uploaded_at = upload.get("uploaded_at")
                if uploaded_at:
                    activity.append(
                        (str(uploaded_at), "Uploaded a resume")
                    )

        activity.sort(key=lambda item: item[0], reverse=True)
        if activity:
            for timestamp, description in activity[:6]:
                st.markdown(f"- **{description}** ? {timestamp}")
        elif PUBLIC_DEMO_MODE:
            st.caption("Personal activity is not collected or displayed in the public demo.")
        else:
            st.caption("Your saved-role, application and resume activity will appear here.")

        st.caption(
            "Match scores are estimates based on available profile evidence, "
            "not predictions of hiring outcomes. Applications are never submitted automatically."
        )
    elif page == "Find Jobs": _render_jobs("Explore roles", "Find jobs", "Search the local job library and connected permitted sources.")
    elif page == "Matched Jobs": _render_jobs("Ranked by your profile", "Matched jobs", "All eligible local listings are ranked by the profile evidence available; choose a posting window or close-match filter to narrow them.", matched=True)
    elif page == "Saved Jobs": _render_jobs("Your shortlist.", "Saved jobs", "Roles you have saved for a closer look.", saved=True)
    elif page == "Application Tracker":
        _heading("Keep the thread", "Application tracker", "Track your progress in one place. Updating a status never submits an application.")
        status = st.selectbox("Filter by status", ["All", *APPLICATION_STATUSES])
        jobs = list_jobs(status=status, tracked_only=True)
        st.caption(f"{len(jobs)} tracked records")
        if jobs: st.download_button("Download tracker", jobs_to_xlsx(jobs), file_name="jobhunter_tracker.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        for i, job in enumerate(jobs): _job_card(job, i)
        if not jobs: st.info("The sample tracker is intentionally empty in this read-only demo." if PUBLIC_DEMO_MODE else "Your tracker is ready. Choose an application status on any job card to add a role here.")
    elif page == "Resume Profile":
        if PUBLIC_DEMO_MODE:
            sample_profile = get_profile()
            trial_profile = st.session_state.get("public_trial_profile")
            profile = trial_profile or sample_profile
            _heading("Try your own criteria", "Resume profile", "Explore how JobHunter AI evaluates job matches using criteria you enter.")
            st.info("Read-only public demo · no resume upload, parsing, or personal profile is saved. Trial inputs remain in this browser session only.")

            if trial_profile:
                st.success("Your trial profile is active. Job matching will use these criteria.")
                display_name = "Your trial profile"
            else:
                display_name = sample_profile["full_name"]
                st.caption("The fictional sample profile is active by default. You can try your own criteria below.")

            with st.container(border=True):
                st.markdown(f"**{display_name}**")
                st.write(f"**Target roles:** {', '.join(profile['target_roles']) or 'Not specified'}")
                st.write(f"**Skills:** {', '.join(profile['skills']) or 'Not specified'}")
                st.write("**Preferred location:** Bengaluru")
                st.write(f"**Experience:** {escape(profile['experience_level'] or 'Not specified')}")

            st.divider()
            st.subheader("Try Your Profile")
            st.caption("Enter target roles and skills separated by commas. No name, email, resume, or other personal details are requested.")
            with st.form("public_trial_profile_form"):
                roles_text = st.text_input("Target roles", placeholder="e.g. Data Analyst, Business Analyst")
                skills_text = st.text_input("Skills", placeholder="e.g. Excel, SQL, Python, Power BI")
                experience = st.selectbox(
                    "Experience range",
                    ["", "Entry level", "1–3 years", "3–5 years", "5–8 years", "8+ years"],
                )
                submitted = st.form_submit_button("Try this profile", type="primary")

            if submitted:
                if not any(value.strip() for value in (roles_text, skills_text, experience)):
                    st.warning("Enter at least one target role, skill, or experience range.")
                else:
                    st.session_state["public_trial_profile"] = _public_trial_values(roles_text, skills_text, experience)
                    st.rerun()

            if trial_profile and st.button("Reset to fictional sample profile", key="reset_public_trial_profile"):
                st.session_state.pop("public_trial_profile", None)
                st.rerun()
            return
        _heading("Make matches personal", "Resume profile", "Your profile stays in the local SQLite database on this computer.")
        _resume_upload_section()
        p = get_profile()
        st.subheader("Manual profile")
        source_names = {"manual": "manual entry", "reviewed_resume_extraction": "reviewed resume extraction"}
        sources = p.get("field_sources", {})
        source_summary = " · ".join(
            f"{label}: {source_names.get(sources.get(key), 'manual entry')}"
            for label, key in (("Name", "full_name"), ("Email", "email"), ("Skills", "skills"), ("Target roles", "target_roles"))
        )
        st.caption(f"Profile field sources · {source_summary}. Structured resume details are kept separately below the review section.")
        with st.form("profile_form"):
            name = st.text_input("Name", p.get("full_name", ""))
            email = st.text_input("Email", p.get("email", ""))
            roles = st.text_input("Target roles · comma separated", ", ".join(p.get("target_roles", [])))
            skills = st.text_input("Skills · comma separated", ", ".join(p.get("skills", [])), help="Used for transparent skill-overlap match scores.")
            locations = st.text_input("Preferred locations · comma separated", ", ".join(p.get("locations", [])))
            level = st.selectbox("Experience level", ["", "Entry level", "1–3 years", "3–5 years", "5–8 years", "8+ years"], index=( ["", "Entry level", "1–3 years", "3–5 years", "5–8 years", "8+ years"].index(p.get("experience_level", "")) if p.get("experience_level", "") in ["", "Entry level", "1–3 years", "3–5 years", "5–8 years", "8+ years"] else 0))
            resume = st.text_area("Resume notes (optional)", p.get("resume_text", ""), height=160, help="Plain text only; stored locally and not sent to a service.")
            saved = st.form_submit_button("Save profile", type="secondary")
            if saved:
                to_list = lambda val: [v.strip() for v in val.split(",") if v.strip()]
                save_profile({"full_name": name, "email": email, "target_roles": to_list(roles), "skills": to_list(skills), "locations": to_list(locations), "experience_level": level, "resume_text": resume})
                st.success("Profile saved locally.")

        st.divider()
        st.subheader("Overall Skill Gap Analysis")
        st.caption(
            "Recurring skill requirements across non-demo job listings, compared "
            "with confirmed resume evidence. This analysis does not change match scores."
        )

        confirmed_data = get_resume_profile_details()
        confirmed_details = confirmed_data.get("details", {}) if confirmed_data else {}
        available_jobs = list_jobs(include_demo=False)
        overall = analyze_overall_skill_gaps(
            available_jobs,
            resume_details=confirmed_details,
            profile=p,
        )

        if not overall["skills"]:
            st.info("No identifiable skill requirements were found in the available non-demo job listings.")
        else:
            required_skills = [
                item for item in overall["skills"] if item["required_in"] > 0
            ]
            if required_skills:
                st.markdown("**Most recurring required skills**")
                for item in required_skills[:10]:
                    st.write(
                        f"- **{item['skill']}** ? required in {item['required_in']} "
                        f"job(s); detected in {item['detected_in_resume']}, "
                        f"not detected in {item['not_detected_in_resume']}, "
                        f"unclear in {item['unclear_in_resume']}."
                    )
            else:
                st.info("No clearly required skills were identified across the available job listings.")

            preferred_skills = [
                item for item in overall["skills"] if item["preferred_in"] > 0
            ]
            if preferred_skills:
                with st.expander("Recurring preferred skills"):
                    for item in preferred_skills[:10]:
                        st.write(
                            f"- **{item['skill']}** ? preferred in "
                            f"{item['preferred_in']} job(s)."
                        )

            st.caption(
                f"Based on {overall['jobs_analyzed']} non-demo job listings. "
                "Not detected means the skill was not found in confirmed resume "
                "evidence; it does not mean you lack the skill. Manually entered "
                "profile skills are not treated as verified resume evidence."
            )
    elif page == "JD Analyzer":
        _heading("Understand the requirements", "JD Analyzer", "Paste a job description to identify recognized skills and compare them with your confirmed resume evidence.")

        if PUBLIC_DEMO_MODE:
            st.info("JD Analyzer is available in your private local workspace. The public demo does not use fictional profiles as resume evidence.")
        else:
            with st.form("jd_analyzer_form"):
                jd_input = st.text_area(
                    "Paste job description",
                    height=280,
                    placeholder="Paste the complete job description here...",
                    key="jd_analyzer_text",
                )
                submitted = st.form_submit_button("Analyze JD", type="primary")

            if submitted:
                if not jd_input.strip():
                    st.warning("Paste a job description before starting the analysis.")
                else:
                    requirements = extract_job_requirements({"description": jd_input})
                    confirmed_data = get_resume_profile_details()
                    confirmed_details = confirmed_data.get("details", {}) if confirmed_data else {}
                    has_confirmed_resume = bool(confirmed_details)

                    st.session_state["jd_analyzer_last_text"] = jd_input
                    st.session_state["jd_analyzer_requirements"] = requirements
                    st.session_state["jd_analyzer_has_resume"] = has_confirmed_resume

                    if requirements and has_confirmed_resume:
                        st.session_state["jd_analyzer_result"] = analyze_job_skill_gaps(
                            {"description": jd_input},
                            resume_details=confirmed_details,
                        )
                    else:
                        st.session_state["jd_analyzer_result"] = None

            last_text = st.session_state.get("jd_analyzer_last_text", "")
            if last_text and last_text == st.session_state.get("jd_analyzer_text", ""):
                requirements = st.session_state.get("jd_analyzer_requirements", [])
                result = st.session_state.get("jd_analyzer_result")
                has_confirmed_resume = st.session_state.get("jd_analyzer_has_resume", False)

                st.divider()
                st.subheader("Analysis results")

                if not requirements:
                    st.info("No skills from the current recognized skill catalogue were identified. This does not mean the job has no requirements.")
                elif not has_confirmed_resume:
                    st.warning("No confirmed resume details are available. The job requirements are shown below, but resume gaps and coverage cannot be calculated. Upload and confirm your resume details under Resume Profile.")
                else:
                    st.caption("Comparison uses confirmed resume details only. Manually entered profile skills are not treated as resume evidence.")
                    col1, col2 = st.columns(2)
                    col1.metric("Required skill coverage", result["coverage_label"])
                    col2.metric("Required skills detected", f'{result["required_detected"]}/{result["required_count"]}')

                if requirements:
                    display_requirements = result["requirements"] if result else requirements
                    for priority in ("Required", "Preferred", "Unclassified"):
                        group = [item for item in display_requirements if item["priority"] == priority]
                        if group:
                            st.markdown(f"**{priority} skills ({len(group)})**")
                            for item in group:
                                line = f"- **{item['skill']}**"
                                if result:
                                    line += f" — {item['resume_status']}"
                                    if item["resume_status"] == "Detected":
                                        line += f" ({item['resume_source']})"
                                st.markdown(line)

                    st.caption("Only skills recognized by the current skill catalogue are included. Priority labels are based on wording found near each skill; ambiguous or conflicting wording remains Unclassified. Not detected means not found in confirmed resume evidence, not necessarily that you lack the skill.")
    elif page == "About":
        _heading(
            "Project overview",
            "About JobHunter AI",
            "A local-first job search workspace that brings discovery, transparent fit estimates, and application tracking together.",
        )
        st.markdown('<div class="hero"><div class="eyebrow">Portfolio project</div><h2 style="margin:.3rem 0">A calmer, more explainable job search.</h2><p class="small-muted">Built with Python, Streamlit, SQLite, Pandas, and PyMuPDF. No paid APIs are required.</p></div>', unsafe_allow_html=True)
        st.subheader("How it works")
        steps = st.columns(3)
        for col, number, title, description in zip(
            steps,
            ("01", "02", "03"),
            ("Discover", "Evaluate", "Track"),
            (
                "Fetch public-feed and employer-board listings on demand, with source attribution and India/Bengaluru eligibility rules.",
                "Compare available skills, role, experience, and location evidence using a deterministic local score.",
                "Explore saved jobs and application tracking in the full local application. These features are disabled in this read-only public demo.",
            ),
        ):
            with col:
                st.markdown(
                    f'<section class="job-card"><div class="eyebrow">{number}</div><h3>{title}</h3><p class="small-muted">{description}</p></section>',
                    unsafe_allow_html=True,
                )
        st.subheader("Architecture")
        st.markdown(
            "- **Interface:** Streamlit pages and reusable job cards.\n"
            "- **Sources:** read-only public feeds, including the attributed Himalayas remote API, and employer career-board adapters, each with independent error handling.\n"
            "- **Matching:** local, deterministic scoring with visible component scores and skill evidence.\n"
            "- **Storage (full local application):** SQLite stores profile, listings, saved roles, and application status. Public demo data uses a separate read-only database.\n"
            "- **Resume parsing (full local application):** PDF and DOCX text extraction with editable review before saving confirmed details. Resume uploads and parsing are disabled in the public demo."
        )
        st.subheader("Privacy and boundaries")
        st.markdown(
            "- **Full local application:** Profile data, the SQLite database, and uploaded resumes stay in local project folders. **Public demo:** Trial profile inputs are session-only, the separate demo database is read-only, and resume uploads are disabled.\n"
            "- Resume text is not sent to job sources; only the search term and city are used for feed requests.\n"
            "- The app does not scrape job boards, sign into external accounts, or submit applications.\n"
            "- Remote listings are kept only when India eligibility is established; onsite and hybrid listings are limited to Bengaluru/Bangalore."
        )
        st.info("This public demo is read-only and uses fictional sample data." if PUBLIC_DEMO_MODE else "This local workspace is not a public demo. A portfolio deployment needs separate fictional sample data and a privacy review.")
    elif page == "Settings":
        _heading("Your local setup", "Settings", "Manage the local workspace and understand what is connected.")
        st.markdown("### Data and privacy")
        st.write("This public demo opens a fictional sample database in immutable read-only mode." if PUBLIC_DEMO_MODE else "Job records, saved jobs, application statuses, and profile fields are stored in `data/jobhunter.db` on this computer.")
        st.write("No API keys are included. No applications are submitted automatically.")
        st.markdown("### Source connections")
        st.info("Live listings are fetched on demand from Youth4work, Jobicy, Remote OK, Himalayas, YubHub, and configured employer boards (Fam, Arcana Analytics, Sarvam AI, and Grab). Source failures are reported independently. LinkedIn, Naukri, Indeed, Glassdoor, and Google Jobs open as external searches only; they are not scraped or signed into.")
        st.markdown("### Demo records")
        st.write("Demo records are fictional, labeled in the interface and Excel exports, and have no application URLs.")
    else:
        _heading("Workspace", page, "Choose a section from the navigation.")
