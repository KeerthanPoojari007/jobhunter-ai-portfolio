"""Read-only RSS/Atom adapter for user-provided job-alert feeds."""
from __future__ import annotations

import hashlib
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urlparse


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        return re.sub(r"\s+", " ", unescape(" ".join(self.parts))).strip()


def _local_name(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(element, *names):
    for child in element.iter():
        if _local_name(child.tag) in names and child.text:
            return child.text.strip()
    return ""


def _entry_link(entry):
    for child in entry:
        if _local_name(child.tag) == "link":
            href = child.attrib.get("href", "").strip()
            if href:
                return href
            if child.text:
                return child.text.strip()
    return ""


def _clean_description(value):
    parser = _TextExtractor()
    try:
        parser.feed(value or "")
        return parser.text()
    except Exception:
        return re.sub(r"\s+", " ", value or "").strip()


def _date(value):
    if not value:
        return ""
    try:
        return parsedate_to_datetime(value).isoformat()
    except (TypeError, ValueError, OverflowError):
        return value.strip()


class LinkedInAlertsAdapter:
    """Parse an authorized user-provided RSS or Atom job-alert feed."""

    source_name = "LinkedIn job alerts (user-provided feed)"
    max_bytes = 2 * 1024 * 1024

    def __init__(self, feed_url: str = ""):
        self.feed_url = (feed_url or "").strip()

    def fetch_jobs(self, query: str = "", location: str = "") -> list[dict]:
        if not self.feed_url:
            return []

        parsed = urlparse(self.feed_url)
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError("Job-alert feed URL must use HTTPS.")

        request = urllib.request.Request(
            self.feed_url,
            headers={
                "User-Agent": "JobHunterAI/1.0",
                "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
            },
        )

        with urllib.request.urlopen(request, timeout=15) as response:
            if response.status != 200:
                raise ValueError(f"Feed returned HTTP {response.status}.")
            content = response.read(self.max_bytes + 1)

        if len(content) > self.max_bytes:
            raise ValueError("Feed is larger than the 2 MB limit.")

        root = ET.fromstring(content)
        entries = [
            element for element in root.iter()
            if _local_name(element.tag) in {"item", "entry"}
        ]

        jobs = []
        for entry in entries:
            title = _child_text(entry, "title")
            link = _entry_link(entry)
            description = _clean_description(
                _child_text(entry, "description", "summary", "content", "encoded")
            )
            company = _child_text(entry, "company", "author")
            if not company:
                match = re.search(r"\bat\s+(.+?)(?:\s*[|–—-]\s*.*)?$", title, re.I)
                company = match.group(1).strip() if match else ""

            job_location = _child_text(entry, "location")
            if not job_location:
                location_match = re.search(
                    r"\b(?:Location|Based in):\s*([^|<\n]+)",
                    description,
                    re.I,
                )
                job_location = location_match.group(1).strip() if location_match else ""

            if not title or not company:
                continue

            searchable = f"{title} {company} {job_location} {description}".casefold()
            if query:
                terms = [
                    term.casefold()
                    for term in re.split(r"\s+OR\s+|\s+", query)
                    if term.strip()
                ]
                if terms and not any(term in searchable for term in terms):
                    continue
            if location and location.casefold() not in searchable:
                continue

            source_id = _child_text(entry, "guid", "id") or link
            if not source_id:
                source_id = hashlib.sha256(
                    f"{title}|{company}|{job_location}".encode()
                ).hexdigest()

            jobs.append({
                "source": self.source_name,
                "source_id": source_id,
                "title": title,
                "company": company,
                "location": job_location or "Not specified",
                "work_mode": "Not specified",
                "employment_type": "Not specified",
                "experience": "",
                "salary": "",
                "description": description,
                "skills": [],
                "url": link,
                "posted_at": _date(
                    _child_text(entry, "pubdate", "published", "updated")
                ),
                "last_updated_at": "",
            })

        return jobs
