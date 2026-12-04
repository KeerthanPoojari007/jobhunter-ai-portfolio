"""Deterministic, offline PDF text extraction and resume field parsing.

The parser only reports information found in the document. Ambiguous values stay
empty or in their original section text for the user to review.
"""
from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from typing import Any
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

import pymupdf

PARSER_VERSION = "4"
MAX_PDF_BYTES = 15 * 1024 * 1024
MAX_DOCX_BYTES = 15 * 1024 * 1024
MAX_DOCX_XML_BYTES = 32 * 1024 * 1024
MAX_EXTRACTED_CHARACTERS = 250_000


class PDFResumeError(ValueError):
    """Base class for a PDF that cannot be parsed locally."""


class DOCXResumeError(ValueError):
    """Raised when a DOCX cannot be read safely or contains no text."""


class ScannedOrEmptyPDFError(PDFResumeError):
    """Raised when the PDF has no selectable text, as in image-only scans."""


_HEADING_ALIASES = {
    "professional summary": "summary", "summary": "summary", "profile": "summary",
    "professional profile": "summary", "career summary": "summary", "about me": "summary",
    "work experience": "experience", "professional experience": "experience",
    "experience": "experience", "employment history": "experience", "work history": "experience",
    "internships": "experience", "internship experience": "experience", "industry experience": "experience",
    "technical skills": "skills", "skills": "skills", "core competencies": "skills",
    "technologies": "skills", "tools and technologies": "skills", "technical proficiencies": "skills",
    "education": "education", "academic background": "education", "qualifications": "education",
    "certifications": "certifications", "certification": "certifications", "certificates": "certifications",
    "certifications and licenses": "certifications", "licenses and certifications": "certifications",
    "licenses": "certifications", "licenses and certificates": "certifications",
    "certificates and training": "certifications", "courses and certifications": "certifications",
    "projects": "projects", "selected projects": "projects", "key projects": "projects",
    "achievements": "achievements", "key achievements": "achievements", "awards and achievements": "achievements",
    "awards": "achievements", "honors and awards": "achievements", "honours and awards": "achievements",
    "additional information": "additional_information", "additional details": "additional_information",
    "target roles": "target_roles", "target job roles": "target_roles", "desired roles": "target_roles",
    "roles of interest": "target_roles",
}
_CERTIFICATION_PREFIX_RE = re.compile(
    r"^(?:certifications?|certificates?|licenses?|licences?)\s*[:：—–-]\s*(.+)$", re.I
)
_TECHNOLOGY_CATALOG = (
    "scikit-learn", "power bi", "microsoft excel", "node.js", "asp.net", "c++", "c#",
    ".net", "postgresql", "javascript", "typescript", "tensorflow", "pytorch",
    "kubernetes", "mongodb", "mysql", "sqlite", "tableau", "salesforce", "streamlit",
    "fastapi", "django", "flask", "react", "angular", "vue", "pandas", "numpy",
    "spark", "hadoop", "docker", "aws", "azure", "gcp", "git", "github", "linux",
    "jupyter", "excel", "sql", "python", "java", "html", "css", "sap", "jira",
    "looker", "matlab", "arduino", "firebase", "rest api", "postgres", "php", "ruby",
)
_TECHNOLOGY_LABELS = {
    "power bi": "Power BI", "microsoft excel": "Microsoft Excel", "node.js": "Node.js",
    "asp.net": "ASP.NET", "postgresql": "PostgreSQL", "javascript": "JavaScript",
    "typescript": "TypeScript", "tensorflow": "TensorFlow", "pytorch": "PyTorch",
    "kubernetes": "Kubernetes", "mongodb": "MongoDB", "mysql": "MySQL",
    "sqlite": "SQLite", "tableau": "Tableau", "salesforce": "Salesforce",
    "streamlit": "Streamlit", "fastapi": "FastAPI", "django": "Django", "flask": "Flask",
    "react": "React", "angular": "Angular", "vue": "Vue", "pandas": "Pandas",
    "numpy": "NumPy", "spark": "Spark", "hadoop": "Hadoop", "docker": "Docker",
    "aws": "AWS", "azure": "Azure", "gcp": "GCP", "git": "Git", "github": "GitHub",
    "linux": "Linux", "jupyter": "Jupyter", "python": "Python", "java": "Java",
    "html": "HTML", "css": "CSS", "sap": "SAP", "jira": "Jira", "looker": "Looker",
    "matlab": "MATLAB", "arduino": "Arduino", "firebase": "Firebase", "php": "PHP", "ruby": "Ruby",
}
_EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
_MONTH = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
_DATE_RE = re.compile(
    rf"\b(?:{_MONTH}\s+)?(?:19|20)\d{{2}}\s*(?:[-–—]|to)\s*"
    rf"(?:(?:{_MONTH}\s+)?(?:19|20)\d{{2}}|Present|Current|Now)\b|"
    rf"\b{_MONTH}\s+(?:19|20)\d{{2}}\s*(?:[-–—]|to)\s*(?:Present|Current|Now)\b",
    re.I,
)
_BULLET_RE = re.compile(r"^\s*(?:[•●▪◦‣*-]|\d+[.)])\s*")
_TITLE_WORDS = re.compile(
    r"\b(engineer|developer|analyst|manager|designer|consultant|architect|director|"
    r"specialist|administrator|scientist|lead|intern|officer|coordinator|product owner|"
    r"researcher|accountant|technician|executive|associate|president|founder)\b", re.I,
)
_COMPANY_HINTS = re.compile(r"\b(inc\.?|llc|ltd\.?|limited|corp\.?|corporation|company|co\.?|technologies|systems|solutions|labs|group|studio|university|bank)\b", re.I)


def extract_pdf_text(pdf_bytes: bytes) -> tuple[str, int]:
    """Extract selectable text locally; scanned/image-only PDFs are reported clearly."""
    if not pdf_bytes:
        raise ScannedOrEmptyPDFError("The PDF is empty.")
    if len(pdf_bytes) > MAX_PDF_BYTES:
        raise PDFResumeError("The PDF exceeds the 15 MB local parsing limit.")
    try:
        document = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except (pymupdf.FileDataError, RuntimeError, ValueError) as exc:
        raise PDFResumeError("This file could not be opened as a PDF.") from exc

    try:
        if document.needs_pass:
            raise PDFResumeError("This PDF is password-protected. Unlock it before parsing.")
        page_count = document.page_count
        text = "\n".join(page.get_text("text", sort=True) for page in document)
    except PDFResumeError:
        raise
    except Exception as exc:  # malformed page objects can raise varied MuPDF errors
        raise PDFResumeError("Text could not be extracted from this PDF.") from exc
    finally:
        document.close()

    text = _normalise_text(text)
    if not text.strip():
        raise ScannedOrEmptyPDFError(
            "No selectable text was found. The PDF may be scanned or image-only; OCR is not included."
        )
    if len(text) > MAX_EXTRACTED_CHARACTERS:
        text = text[:MAX_EXTRACTED_CHARACTERS]
    return text, page_count


def parse_saved_pdf(path: str | Path) -> dict[str, Any]:
    """Read a saved local PDF path and return extracted text plus structured fields."""
    pdf_path = Path(path)
    try:
        payload = pdf_path.read_bytes()
    except OSError as exc:
        raise PDFResumeError("The saved PDF could not be read from the resumes folder.") from exc
    text, page_count = extract_pdf_text(payload)
    result = parse_resume_text(text)
    result["page_count"] = page_count
    result["character_count"] = len(text)
    result["parser_version"] = PARSER_VERSION
    return result


def extract_docx_text(docx_bytes: bytes) -> str:
    """Extract Word paragraphs and table text locally without expanding archives to disk."""
    if not docx_bytes:
        raise DOCXResumeError("The DOCX is empty.")
    if len(docx_bytes) > MAX_DOCX_BYTES:
        raise DOCXResumeError("The DOCX exceeds the 15 MB local parsing limit.")

    try:
        with ZipFile(BytesIO(docx_bytes)) as archive:
            info = archive.getinfo("word/document.xml")
            if info.file_size > MAX_DOCX_XML_BYTES:
                raise DOCXResumeError("The DOCX document content is too large to parse safely.")
            with archive.open(info) as document_xml:
                xml_bytes = document_xml.read(MAX_DOCX_XML_BYTES + 1)
            if len(xml_bytes) > MAX_DOCX_XML_BYTES:
                raise DOCXResumeError("The DOCX document content is too large to parse safely.")
            root = ElementTree.fromstring(xml_bytes)
    except DOCXResumeError:
        raise
    except (BadZipFile, OSError, KeyError, RuntimeError, ElementTree.ParseError) as exc:
        raise DOCXResumeError("This file could not be opened as a DOCX document.") from exc

    namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    for deleted in root.findall(f".//{namespace}del"):
        for parent in root.iter():
            if deleted in list(parent):
                parent.remove(deleted)
                break

    paragraphs: list[str] = []
    extracted_characters = 0
    for paragraph in root.iter(f"{namespace}p"):
        parts: list[str] = []
        for element in paragraph.iter():
            if element.tag == f"{namespace}t":
                parts.append(element.text or "")
            elif element.tag == f"{namespace}tab":
                parts.append(" ")
            elif element.tag in {f"{namespace}br", f"{namespace}cr"}:
                parts.append("\n")
        line = "".join(parts).strip()
        if line:
            paragraphs.append(line)
            extracted_characters += len(line) + 1
            if extracted_characters >= MAX_EXTRACTED_CHARACTERS:
                break

    text = _normalise_text("\n".join(paragraphs))
    if not text.strip():
        raise DOCXResumeError("No text content was found in this DOCX document.")
    return text[:MAX_EXTRACTED_CHARACTERS]


def parse_saved_docx(path: str | Path) -> dict[str, Any]:
    """Read a saved local DOCX and return extracted text plus reviewed-field candidates."""
    docx_path = Path(path)
    try:
        payload = docx_path.read_bytes()
    except OSError as exc:
        raise DOCXResumeError("The saved DOCX could not be read from the resumes folder.") from exc
    text = extract_docx_text(payload)
    result = parse_resume_text(text)
    result["character_count"] = len(text)
    result["parser_version"] = PARSER_VERSION
    return result


def parse_resume_text(text: str) -> dict[str, Any]:
    """Extract conservative fields from text; no model, network, or inferred targets."""
    clean = _normalise_text(text)
    if not clean.strip():
        raise ScannedOrEmptyPDFError("No resume text was available to parse.")

    lines = [line.strip() for line in clean.splitlines()]
    sections = _split_sections(lines)
    preamble = sections.pop("_preamble", [])
    email_match = _EMAIL_RE.search(clean)
    phone = _extract_phone("\n".join(preamble))

    name = ""
    for line in preamble[:8]:
        candidate = _EMAIL_RE.sub("", line)
        candidate = re.sub(r"(?:\+?\d[\d\s().-]{7,}\d)", "", candidate).strip(" |,;·—–-•")
        words = candidate.split()
        if (1 < len(words) <= 5 and len(candidate) <= 70 and
                not re.search(r"https?://|www\.|linkedin|@|\d{3,}", candidate, re.I) and
                not _TITLE_WORDS.search(candidate) and not _is_section_heading(candidate)):
            name = candidate
            break

    skills = _split_list_section(sections.get("skills", []))
    targets = _split_list_section(sections.get("target_roles", []))
    summary = _join_section(sections.get("summary", []))
    return {
        "full_name": name,
        "email": email_match.group(0) if email_match else "",
        "phone": phone,
        "professional_summary": summary,
        "work_experience": _parse_experience(sections.get("experience", [])),
        "technical_skills": skills,
        "education": _clean_bullets(sections.get("education", [])),
        "achievements": _clean_bullets(sections.get("achievements", [])),
        "certifications": _clean_bullets(sections.get("certifications", [])),
        "additional_information": _clean_bullets(sections.get("additional_information", [])),
        "projects": _parse_projects(sections.get("projects", []), skills),
        "target_job_roles": targets,
    }


def _normalise_text(value: str) -> str:
    value = value.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"[\t\f\v ]+", " ", value)
    value = re.sub(r"\n[ \t]+", "\n", value)
    return value.strip()


def _heading_key(line: str) -> str | None:
    heading = re.sub(r"\s+", " ", line.strip(" :|—–-\t")).casefold()
    heading = re.sub(r"\s*\([^)]*\)\s*$", "", heading).strip()
    normalized = re.sub(r"\s*(?:&|/|\+)\s*", " and ", heading)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return _HEADING_ALIASES.get(normalized) or _HEADING_ALIASES.get(heading)


def _is_section_heading(line: str) -> bool:
    return _heading_key(line) is not None


def _split_sections(lines: list[str]) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {"_preamble": []}
    current = "_preamble"
    for raw_line in lines:
        line = raw_line.strip()
        key = _heading_key(line) if line else None
        if key:
            current = key
            sections.setdefault(current, [])
        elif line and (inline_cert := _CERTIFICATION_PREFIX_RE.match(line)):
            sections.setdefault("certifications", []).append(inline_cert.group(1).strip())
        elif line:
            sections.setdefault(current, []).append(line)
    return sections


def _join_section(lines: list[str]) -> str:
    return " ".join(_clean_bullets(lines)).strip()


def _clean_bullets(lines: list[str]) -> list[str]:
    return [value for line in lines if (value := _BULLET_RE.sub("", line).strip())]


def _split_list_section(lines: list[str]) -> list[str]:
    values: list[str] = []
    for line in _clean_bullets(lines):
        for part in re.split(r"[,;|•·\n]", line):
            item = part.strip(" \t:–—-")
            if item and item.casefold() not in {v.casefold() for v in values}:
                values.append(item)
    return values


def _extract_phone(text: str) -> str:
    for match in re.finditer(r"(?<!\w)(\+?\d[\d\s().-]{6,}\d)(?!\w)", text):
        value = match.group(1).strip()
        digits = re.sub(r"\D", "", value)
        if 8 <= len(digits) <= 15:
            return value
    return ""


def _extract_dates(line: str) -> tuple[str, str]:
    match = _DATE_RE.search(line)
    if not match:
        return "", line.strip()
    remainder = (line[:match.start()] + " " + line[match.end():]).strip(" |,;·—–-\t")
    return re.sub(r"\s+", " ", match.group(0)).strip(), remainder


def _identity_parts(line: str) -> tuple[str, str]:
    value = line.strip(" |,;·—–-\t")
    if not value:
        return "", ""
    at_match = re.match(r"^(.+?)\s+(?:at|@)\s+(.+)$", value, re.I)
    if at_match:
        return at_match.group(1).strip(), at_match.group(2).strip()
    parts = [part.strip() for part in re.split(r"\s+[|•–—]\s+", value) if part.strip()]
    if len(parts) >= 2:
        first, second = parts[0], parts[1]
        if _COMPANY_HINTS.search(first) and not _COMPANY_HINTS.search(second):
            return second, first
        if _TITLE_WORDS.search(second) and not _TITLE_WORDS.search(first):
            return second, first
        return first, second
    return "", ""


def _parse_experience(lines: list[str]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None

    def start() -> dict[str, Any]:
        nonlocal current
        current = {"job_title": "", "company": "", "dates": "", "responsibilities": []}
        entries.append(current)
        return current

    for raw in lines:
        bullet_match = _BULLET_RE.match(raw)
        line = _BULLET_RE.sub("", raw).strip()
        if not line:
            continue
        if bullet_match:
            if current is None:
                start()
            current["responsibilities"].append(line)
            continue

        dates, without_dates = _extract_dates(line)
        title, company = _identity_parts(without_dates)
        if title or company:
            if current is not None and (current["job_title"] or current["company"] or current["dates"]):
                start()
            elif current is None:
                start()
            current["job_title"], current["company"] = title, company
            if dates:
                current["dates"] = dates
            continue

        if dates:
            if current is None:
                start()
            elif current["dates"] and (current["job_title"] or current["company"]):
                start()
            if without_dates:
                t, c = _identity_parts(without_dates)
                if t or c:
                    current["job_title"], current["company"] = t, c
                elif not current["job_title"] and _TITLE_WORDS.search(without_dates):
                    current["job_title"] = without_dates
            current["dates"] = dates
            continue

        if current is None:
            start()
        if not current["job_title"] and _TITLE_WORDS.search(line):
            current["job_title"] = line
        elif not current["company"] and _COMPANY_HINTS.search(line):
            current["company"] = line
        else:
            current["responsibilities"].append(line)

    return [row for row in entries if row["job_title"] or row["company"] or row["dates"] or row["responsibilities"]]


def _project_technologies(text: str, skills: list[str]) -> str:
    """Return only technology/tool names literally present in this project text."""
    candidates = list(_TECHNOLOGY_CATALOG) + list(skills)
    labels = {term.casefold(): _TECHNOLOGY_LABELS.get(term.casefold(), term) for term in _TECHNOLOGY_CATALOG}
    labels.update({skill.casefold(): skill for skill in skills if skill.strip()})
    found: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for term in candidates:
        term = term.strip()
        if len(term) < 3 or term.casefold() in seen:
            continue
        pattern = re.compile(rf"(?<![\w]){re.escape(term)}(?![\w])", re.I)
        match = pattern.search(text)
        if match:
            seen.add(term.casefold())
            found.append((match.start(), match.end(), labels.get(term.casefold(), term)))
    found.sort(key=lambda match: (match[0], -(match[1] - match[0])))
    accepted: list[tuple[int, int, str]] = []
    for candidate in found:
        if any(candidate[0] < end and start < candidate[1] for start, end, _ in accepted):
            continue
        accepted.append(candidate)
    accepted.sort(key=lambda match: match[0])
    return ", ".join(term for _, _, term in accepted)


def _parse_projects(lines: list[str], skills: list[str] | None = None) -> list[dict[str, str]]:
    projects: list[dict[str, str]] = []
    skills = skills or []
    current: dict[str, str] | None = None
    for raw in lines:
        line = _BULLET_RE.sub("", raw).strip()
        if not line:
            continue
        is_bullet = bool(_BULLET_RE.match(raw))
        if is_bullet and current is not None:
            current["details"] = "\n".join(filter(None, (current["details"], line)))
        elif is_bullet:
            # Preserve a description even if PDF extraction omitted its project title.
            current = {"name": "", "details": line, "technologies": ""}
            projects.append(current)
        else:
            match = re.split(r"\s*(?:\||—|–|:|：)\s+", line, maxsplit=1)
            name = match[0].strip()
            details = match[1].strip() if len(match) > 1 else ""
            current = {"name": name, "details": details, "technologies": ""}
            projects.append(current)

    for project in projects:
        project["technologies"] = _project_technologies(project["details"], skills)
    return projects
