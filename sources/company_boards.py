"""Free public company career-board integrations."""
import json
import re
from html import unescape
from urllib.request import Request, urlopen
from datetime import datetime, timezone
from urllib.parse import urlencode
from . import workday


BOARDS = {
    "Fam": "https://api.lever.co/v0/postings/fampay?mode=json",
    "Arcana Analytics": "https://boards-api.greenhouse.io/v1/boards/arcanaanalytics/jobs?content=true",
    "Sarvam AI": "https://api.ashbyhq.com/posting-api/job-board/sarvam",
}

ROLE_TERMS = (
    "data analyst", "business analyst", "data associate",
    "data quality", "quality analyst", "quality assurance",
    "research analyst", "operations analyst", "data scientist",
    "evaluation", "ai trainer", "data curation", "content analyst",
)

def clean_html(value):
    value = re.sub(r"<[^>]+>", " ", value or "")
    return re.sub(r"\s+", " ", unescape(value)).strip()

def to_iso(value, *, epoch_ms=False):
    if value in (None, ""):
        return ""
    try:
        if isinstance(value, (int, float)) or (epoch_ms and str(value).isdigit()):
            stamp = float(value) / (1000 if epoch_ms else 1)
            parsed = datetime.fromtimestamp(stamp, tz=timezone.utc)
        else:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, TypeError, OverflowError, OSError):
        return ""

def fetch_json(url):
    request = Request(url, headers={"User-Agent": "JobHunterAI/1.0"})
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))

def relevant(title, location):
    title_text = (title or "").lower()
    location_text = (location or "").lower()
    role_ok = any(term in title_text for term in ROLE_TERMS)
    location_ok = any(term in location_text for term in (
        "india", "bengaluru", "bangalore", "remote", "coimbatore"
    ))
    return role_ok and location_ok

def _fetch_fam():
    results = []
    for item in fetch_json(BOARDS["Fam"]):
        categories = item.get("categories") or {}
        location = categories.get("location") or item.get("country") or ""
        title = item.get("text") or ""
        if relevant(title, location):
            results.append({
                "source": "Fam (Lever)",
                "source_id": item.get("id", ""),
                "posted_at": to_iso(item.get("createdAt"), epoch_ms=True),
                "title": title,
                "company": "Fam",
                "location": location,
                "work_mode": item.get("workplaceType") or "Not specified",
                "employment_type": categories.get("commitment") or "Not specified",
                "description": clean_html(item.get("descriptionPlain") or item.get("description")),
                "url": item.get("hostedUrl") or item.get("applyUrl") or "",
                "skills": [],
            })
    return results


def _fetch_arcana():
    results = []
    data = fetch_json(BOARDS["Arcana Analytics"])
    for item in data.get("jobs", []):
        location_data = item.get("location") or {}
        location = location_data.get("name", "") if isinstance(location_data, dict) else str(location_data)
        title = item.get("title", "")
        if relevant(title, location):
            results.append({
                "source": "Arcana Analytics (Greenhouse)",
                "source_id": str(item.get("id", "")),
                "posted_at": "",
                "last_updated_at": to_iso(item.get("updated_at")),
                "title": title,
                "company": item.get("company_name") or "Arcana Analytics",
                "location": location,
                "work_mode": "Not specified",
                "employment_type": "Not specified",
                "description": clean_html(item.get("content", "")),
                "url": item.get("absolute_url", ""),
                "skills": [],
            })
    return results


def _fetch_sarvam():
    results = []
    data = fetch_json(BOARDS["Sarvam AI"])
    for item in data.get("jobs", []):
        title = item.get("title", "")
        location = item.get("location") or ""
        if relevant(title, location):
            results.append({
                "source": "Sarvam AI (Ashby)",
                "source_id": str(item.get("id", "")),
                "posted_at": to_iso(item.get("publishedAt")),
                "title": title,
                "company": "Sarvam AI",
                "location": location,
                "work_mode": item.get("workplaceType") or ("Remote" if item.get("isRemote") else "Not specified"),
                "employment_type": item.get("employmentType") or "Not specified",
                "description": clean_html(item.get("descriptionPlain") or item.get("descriptionHtml")),
                "url": item.get("jobUrl") or item.get("applyUrl") or "",
                "skills": [],
            })
    return results


def _fetch_grab():
    results = []
    errors = []
    base = "https://api.smartrecruiters.com/v1/companies/Grab/postings"
    offset = 0

    while True:
        params = urlencode({"country": "in", "limit": 100, "offset": offset})
        data = fetch_json(f"{base}?{params}")
        items = data.get("content", [])
        if not items:
            break

        for item in items:
            try:
                location_data = item.get("location") or {}
                location = location_data.get("fullLocation") or location_data.get("city") or ""
                title = item.get("name") or ""
                if not relevant(title, location):
                    continue

                details = fetch_json(item.get("ref") or f"{base}/{item.get('id')}")
                if not details.get("active", True):
                    continue

                job_ad = details.get("jobAd") or {}
                sections = job_ad.get("sections") or {}
                description = clean_html(" ".join(
                    section.get("text", "") for section in sections.values()
                    if isinstance(section, dict)
                ))
                detail_location = details.get("location") or location_data
                location = detail_location.get("fullLocation") or detail_location.get("city") or location
                employment = details.get("typeOfEmployment") or {}
                work_mode = "Remote" if detail_location.get("remote") else (
                    "Hybrid" if detail_location.get("hybrid") else "On-site"
                )
                experience_match = re.search(
                    r"(\d+(?:\.\d+)?)\s*\+\s*years?[^.]{0,80}experience",
                    description, re.IGNORECASE,
                )
                results.append({
                    "source": "Grab (SmartRecruiters)",
                    "source_id": str(details.get("id") or item.get("id") or ""),
                    "posted_at": to_iso(details.get("releasedDate")),
                    "title": details.get("name") or title,
                    "company": "Grab",
                    "location": location,
                    "work_mode": work_mode,
                    "employment_type": employment.get("label", "Not specified"),
                    "experience": f"{experience_match.group(1)}+ years" if experience_match else "",
                    "description": description,
                    "url": details.get("applyUrl") or details.get("postingUrl") or "",
                    "skills": [],
                })
            except Exception as exc:
                errors.append(f"Listing {item.get('id', 'unknown')}: {exc}")

        offset += len(items)
        if offset >= int(data.get("totalFound", offset)):
            break

    return results, errors


def fetch_company_jobs_detailed():
    """Fetch each employer board independently and retain source-specific errors."""
    fetchers = {
        "Fam": _fetch_fam,
        "Arcana Analytics": _fetch_arcana,
        "Sarvam AI": _fetch_sarvam,
        "Grab": _fetch_grab,
        "Workday": workday.fetch_workday_jobs_detailed,
    }
    jobs_by_source = {}
    errors = {}

    for source_name, fetcher in fetchers.items():
        try:
            if source_name == "Workday":
                result = fetcher()
                jobs_by_source.update(result.get("jobs_by_source", {}))
                if result.get("errors"):
                    errors.update(result["errors"])
            elif source_name == "Grab":
                jobs, detail_errors = fetcher()
                jobs_by_source[source_name] = jobs
                if detail_errors:
                    errors[source_name] = "; ".join(detail_errors[:10])
                    if len(detail_errors) > 10:
                        errors[source_name] += f"; and {len(detail_errors) - 10} more detail errors"
            else:
                jobs_by_source[source_name] = fetcher()
        except Exception as exc:
            jobs_by_source[source_name] = []
            errors[source_name] = str(exc)

    return {"jobs_by_source": jobs_by_source, "errors": errors}


def fetch_company_jobs():
    """Backward-compatible flat list of employer-board jobs."""
    detailed = fetch_company_jobs_detailed()
    return [
        job
        for source_jobs in detailed["jobs_by_source"].values()
        for job in source_jobs
    ]
