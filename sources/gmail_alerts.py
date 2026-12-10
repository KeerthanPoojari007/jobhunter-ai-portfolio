"""Read-only Gmail adapter for LinkedIn job-alert emails."""
from __future__ import annotations

import base64
import hashlib
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit


ROOT_DIR = Path(__file__).resolve().parents[1]
CREDENTIALS_DIR = ROOT_DIR / "credentials"
CLIENT_SECRET_FILE = CREDENTIALS_DIR / "client_secret.json"
TOKEN_FILE = CREDENTIALS_DIR / "token.json"

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]
SENDERS = ("jobalerts-noreply@linkedin.com", "jobs-noreply@linkedin.com")
SOURCE_NAME = "LinkedIn job alerts (Gmail)"

JOB_URL_PATTERN = re.compile(
    r"https?://(?:www\.)?linkedin\.com/(?:comm/)?jobs/view/\d+/?[^\s<>]*",
    re.I,
)
JOB_ID_PATTERN = re.compile(r"/jobs/view/(\d+)", re.I)

IGNORED_LINES = (
    "apply with resume",
    "view job:",
    "this company is actively hiring",
    "your job alert for",
    "your job alert:",
    "hi ",
    "hello ",
)


class _HTMLTextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        return unescape(" ".join(self.parts))


def _decode_body(data: str) -> str:
    if not data:
        return ""
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode(
            "utf-8", errors="replace"
        )
    except (ValueError, TypeError):
        return ""


def _payload_text(payload: dict) -> tuple[str, str]:
    """Return plain-text and HTML bodies from a Gmail message payload."""
    plain_parts = []
    html_parts = []

    def walk(part):
        mime_type = part.get("mimeType", "").lower()
        body = part.get("body", {})
        if body.get("data"):
            decoded = _decode_body(body["data"])
            if mime_type == "text/plain":
                plain_parts.append(decoded)
            elif mime_type == "text/html":
                html_parts.append(decoded)

        for child in part.get("parts", []) or []:
            walk(child)

    walk(payload or {})
    return "\n".join(plain_parts), "\n".join(html_parts)


def _message_text(payload: dict) -> str:
    plain, html = _payload_text(payload)
    if plain.strip():
        return plain

    if html.strip():
        parser = _HTMLTextParser()
        parser.feed(html)
        return parser.text()

    return ""


def _canonical_job_url(url: str) -> str:
    url = unescape(url).rstrip(".,);]")
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path.rstrip("/"), "", ""))


def _posted_date(value: str) -> str:
    if not value:
        return ""
    try:
        return parsedate_to_datetime(value).isoformat()
    except (TypeError, ValueError, OverflowError):
        return value.strip()


def _job_lines(segment: str) -> list[str]:
    lines = []
    for raw_line in segment.splitlines():
        line = " ".join(raw_line.split()).strip(" \t|")
        if not line:
            continue
        lowered = line.casefold()
        if any(lowered.startswith(item) for item in IGNORED_LINES):
            continue
        if lowered in {
            "hybrid", "remote", "on-site", "onsite",
            "full-time", "part-time", "contract",
            "internship", "temporary", "volunteer",
        }:
            continue
        if set(line) <= {"-", "_", "=", " "}:
            continue
        if lowered.startswith(("http://", "https://")):
            continue
        if "is hiring for" in lowered or "based on your alert" in lowered:
            continue
        lines.append(line)
    return lines


def _extract_jobs(body: str, email_date: str, query: str = "") -> list[dict]:
    matches = list(JOB_URL_PATTERN.finditer(body))
    jobs = []
    seen_ids = set()

    for index, match in enumerate(matches):
        start = matches[index - 1].end() if index else 0
        segment = body[start:match.start()]
        lines = _job_lines(segment)

        if len(lines) < 3:
            continue

        title, company, location = lines[-3], lines[-2], lines[-1]

        # Exclude LinkedIn networking recommendations, not job listings.
        if re.search(
            r"\b(?:\d+\s+)?(?:connections?|(?:company|school)\s+alum(?:ni)?)\b",
            location,
            re.I,
        ):
            continue
        url = _canonical_job_url(match.group(0))
        id_match = JOB_ID_PATTERN.search(url)
        source_id = id_match.group(1) if id_match else ""

        if source_id and source_id in seen_ids:
            continue
        if source_id:
            seen_ids.add(source_id)

        if not title or not company:
            continue

        searchable = f"{title} {company} {location}".casefold()
        if query.strip():
            terms = [
                term.strip().strip('"').casefold()
                for term in re.split(r"\s+OR\s+", query, flags=re.I)
                if term.strip()
            ]
            if terms and not any(term in searchable for term in terms):
                continue

        if not source_id:
            source_id = hashlib.sha256(url.encode("utf-8")).hexdigest()

        jobs.append({
            "source": SOURCE_NAME,
            "source_id": source_id,
            "title": title,
            "company": company,
            "location": location or "Not specified",
            "work_mode": "Not specified",
            "employment_type": "Not specified",
            "experience": "",
            "salary": "",
            "description": "",
            "skills": [],
            "url": url,
            "posted_at": email_date,
            "last_updated_at": "",
        })

    return jobs


class GmailLinkedInAlertsAdapter:
    """Read LinkedIn job alerts through the user's local Gmail OAuth token."""

    def __init__(self, client_secret_file=None, token_file=None):
        self.client_secret_file = Path(client_secret_file or CLIENT_SECRET_FILE)
        self.token_file = Path(token_file or TOKEN_FILE)

    def _service(self):
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build

        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        credentials = None

        if self.token_file.exists():
            credentials = Credentials.from_authorized_user_file(
                str(self.token_file), SCOPES
            )

        if credentials and credentials.expired and credentials.refresh_token:
            credentials.refresh(Request())

        if not credentials or not credentials.valid:
            if not self.client_secret_file.is_file():
                raise FileNotFoundError(
                    "Google OAuth client file not found at "
                    f"{self.client_secret_file}"
                )
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self.client_secret_file), SCOPES
            )
            credentials = flow.run_local_server(
                host="127.0.0.1",
                bind_addr="127.0.0.1",
                port=0,
            )

        self.token_file.write_text(credentials.to_json(), encoding="utf-8")
        return build("gmail", "v1", credentials=credentials, cache_discovery=False)

    def fetch_jobs(self, query: str = "", location: str = "", max_emails: int = 100):
        """Fetch recent LinkedIn alert emails and extract their job listings."""
        service = self._service()
        sender_query = (
            "{from:jobalerts-noreply@linkedin.com "
            "from:jobs-noreply@linkedin.com} newer_than:90d"
        )

        response = service.users().messages().list(
            userId="me",
            q=sender_query,
            maxResults=max(1, min(int(max_emails), 100)),
        ).execute()

        messages = response.get("messages", []) or []
        jobs = []
        seen = set()

        for item in messages:
            message = service.users().messages().get(
                userId="me",
                id=item["id"],
                format="full",
            ).execute()

            headers = {
                header.get("name", "").casefold(): header.get("value", "")
                for header in message.get("payload", {}).get("headers", [])
            }
            sender = headers.get("from", "").casefold()

            if not any(address in sender for address in SENDERS):
                continue

            body = _message_text(message.get("payload", {}))
            email_date = _posted_date(headers.get("date", ""))

            for job in _extract_jobs(body, email_date, query):
                key = job["source_id"]
                if key not in seen:
                    seen.add(key)
                    jobs.append(job)

        return jobs
