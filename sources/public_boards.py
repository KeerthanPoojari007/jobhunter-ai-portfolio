"""Read-only public job search APIs with no account credentials."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .company_boards import clean_html

YOUTH4WORK_URL = "https://mcp.youth4work.com/api/v1/public/tools/search_jobs"
JOBICY_URL = "https://jobicy.com/api/jobs"
YUBHUB_URL = "https://api.yubhub.co/search"
YUBHUB_DETAIL_URL = "https://api.yubhub.co/stats/job/{}"
REMOTEOK_URL = "https://remoteok.com/api"
HIMALAYAS_SEARCH_URL = "https://himalayas.app/jobs/api/search"
_REMOTEOK_CACHE: dict[str, tuple[float, list[dict]]] = {}
_HIMALAYAS_CACHE: dict[str, tuple[float, list[dict], list[str]]] = {}
_JOBICY_CACHE: dict[str, tuple[float, list[dict]]] = {}
_JOBICY_LAST_REQUEST = 0.0
_YUBHUB_CACHE: dict[str, tuple[float, list[dict], list[str]]] = {}


def _request_json(url: str, *, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"User-Agent": "JobHunterAI/1.0 (read-only public job search)", "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=headers, method="POST" if data is not None else "GET")
    with urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def _posted_iso(value) -> str:
    if not value:
        return ""
    raw = str(value).strip()
    if len(raw) == 10 and raw[4] == '-' and raw[7] == '-':
        try:
            return datetime.strptime(raw, "%Y-%m-%d").date().isoformat()
        except ValueError:
            return ""
    parsed = None
    for parser in (
        lambda s: datetime.fromisoformat(s.replace("Z", "+00:00")),
        lambda s: datetime.strptime(s, "%m/%d/%Y %I:%M:%S %p"),
        lambda s: datetime.strptime(s, "%m/%d/%Y"),
    ):
        try:
            parsed = parser(raw)
            break
        except ValueError:
            continue
    if parsed is None:
        return ""
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat(timespec="seconds")


def _job_type(value) -> tuple[str, str]:
    text = ", ".join(map(str, value)) if isinstance(value, list) else str(value or "")
    key = text.casefold().replace("_", "-").replace(" ", "-")
    if "work-from-home" in key or "remote" in key:
        return "Full-time", "Remote"
    if "intern" in key:
        return "Internship", "Not specified"
    if "part" in key:
        return "Part-time", "Not specified"
    if "contract" in key:
        return "Contract", "Not specified"
    if "full" in key:
        return "Full-time", "Not specified"
    return "Not specified", "Not specified"


def fetch_youth4work_jobs(query: str, city: str = "") -> list[dict]:
    """Fetch the newest public India listings (20/page; at most 3 pages)."""
    params = {"query": (query or "data analyst")[:100], "page": 1}
    if city:
        params["city"] = city[:100]
    jobs: list[dict] = []
    for page in range(1, 4):
        params["page"] = page
        payload = _request_json(YOUTH4WORK_URL, body=params)
        for item in payload.get("results", []):
            job_id = item.get("id")
            title = str(item.get("title") or "").strip()
            company = str(item.get("company") or "").strip()
            if not job_id or not title or not company:
                continue
            raw_skills = item.get("skills") or []
            skills = [part.strip() for part in raw_skills.split(",") if part.strip()] if isinstance(raw_skills, str) else [str(part).strip() for part in raw_skills if str(part).strip()]
            summary = item.get("summary") or item.get("description") or item.get("jobDescription") or ""
            description = clean_html(str(summary))
            if skills:
                description = (description + " Requirements/skills: " + ", ".join(skills)).strip()
            employment, work_mode = _job_type(item.get("type"))
            experience = str(item.get("experienceYears") or "").strip()
            if experience in {"0 - 0", "0-0", "0 years"}:
                experience = ""
            salary_raw = item.get("salaryLakhsPerYear")
            salary = f"₹{salary_raw} lakh/year" if salary_raw not in (None, "", 0) else ""
            jobs.append({
                "source": "Youth4work (public API)",
                "source_id": str(job_id),
                "posted_at": _posted_iso(item.get("posted")),
                "title": title,
                "company": company,
                "location": str(item.get("city") or "India"),
                "work_mode": work_mode,
                "employment_type": employment,
                "experience": experience,
                "salary": salary,
                "description": description,
                "url": str(item.get("url") or ""),
                "skills": skills,
            })
        if not payload.get("hasMore") or not payload.get("results"):
            break
    return jobs


def fetch_jobicy_jobs(query: str = "") -> list[dict]:
    """Fetch keyword-filtered India-eligible remote jobs from Jobicy's rolling seven-day public feed."""
    global _JOBICY_LAST_REQUEST
    query_key = " ".join((query or "").split()).casefold()[:80]
    cached = _JOBICY_CACHE.get(query_key)
    if cached and time.monotonic() - cached[0] < 3600:
        return [dict(job) for job in cached[1]]

    # Jobicy asks clients to leave at least one second between feed requests.
    wait = 1.0 - (time.monotonic() - _JOBICY_LAST_REQUEST)
    if wait > 0:
        time.sleep(wait)
    _JOBICY_LAST_REQUEST = time.monotonic()
    params = {"count": 100, "geo": "apac"}
    if query_key:
        params["tag"] = query_key
    url = f"{JOBICY_URL}?{urlencode(params)}"
    payload = _request_json(url)
    jobs: list[dict] = []
    for item in payload.get("jobs", []):
        job_id = item.get("id") or item.get("jobSlug")
        title = str(item.get("jobTitle") or "").strip()
        company = str(item.get("companyName") or "").strip()
        geography = str(item.get("jobGeo") or "").casefold()
        if not any(term in geography for term in ("india", "bengaluru", "bangalore", "mumbai", "delhi", "hyderabad", "pune", "chennai", "kolkata", "noida", "gurugram", "gurgaon", "ahmedabad", "kochi", "coimbatore")):
            continue
        if not job_id or not title or not company:
            continue
        employment, _ = _job_type(item.get("jobType"))
        salary = ""
        if item.get("salaryMin") or item.get("salaryMax"):
            low, high = item.get("salaryMin"), item.get("salaryMax")
            salary = f"{low or ''}{'–' if low and high else ''}{high or ''} {item.get('salaryCurrency') or ''} {item.get('salaryPeriod') or ''}".strip()
        industry = item.get("jobIndustry") or []
        skills = [str(part) for part in industry] if isinstance(industry, list) else [str(industry)]
        excerpt = item.get("jobDescription") or item.get("jobExcerpt") or ""
        description = clean_html(str(excerpt))
        jobs.append({
            "source": "Jobicy (public remote feed)",
            "source_id": str(job_id),
            "posted_at": _posted_iso(item.get("pubDate")),
            "title": title,
            "company": company,
            "location": str(item.get("jobGeo") or "APAC"),
            "work_mode": "Remote",
            "employment_type": employment,
            "experience": str(item.get("jobLevel") or ""),
            "salary": salary,
            "description": description,
            "url": str(item.get("url") or ""),
            "skills": skills,
        })
    _JOBICY_CACHE[query_key] = (time.monotonic(), jobs)
    return [dict(job) for job in jobs]



def _unix_seconds_iso(value) -> str:
    try:
        return datetime.fromtimestamp(float(value), tz=timezone.utc).isoformat(timespec="seconds") if value else ""
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _fetch_himalayas_jobs_detailed(query: str = "") -> tuple[list[dict], list[str]]:
    """Search Himalayas' free API for India-restricted remote roles with attribution."""
    query_key = " ".join((query or "").split()).casefold()[:100]
    cached = _HIMALAYAS_CACHE.get(query_key)
    if cached and time.monotonic() - cached[0] < 3600:
        return [dict(job) for job in cached[1]], list(cached[2])

    jobs: list[dict] = []
    errors: list[str] = []
    seen: set[str] = set()
    total_count = None
    records_seen = 0
    last_page_had_jobs = False
    max_pages = 6
    for page in range(1, max_pages + 1):
        params = urlencode({
            "q": query_key,
            "country": "IN",
            "exclude_worldwide": "true",
            "sort": "recent",
            "page": page,
        })
        try:
            payload = _request_json(f"{HIMALAYAS_SEARCH_URL}?{params}")
        except Exception as exc:
            if page == 1:
                raise
            errors.append(f"page {page} failed after {len(jobs)} results: {exc}")
            break
        if not isinstance(payload, dict) or not isinstance(payload.get("jobs", []), list):
            raise ValueError("Himalayas returned an unexpected response format.")
        if total_count is None:
            try:
                total_count = int(payload.get("totalCount"))
            except (TypeError, ValueError):
                total_count = None
        page_jobs = payload.get("jobs", [])
        if not page_jobs:
            break
        records_seen += len(page_jobs)
        last_page_had_jobs = True
        for item in page_jobs:
            if not isinstance(item, dict):
                continue
            restrictions = item.get("locationRestrictions") or []
            if not isinstance(restrictions, list) or not any(str(country).strip().casefold() == "india" for country in restrictions):
                continue
            title = str(item.get("title") or "").strip()
            company = str(item.get("companyName") or "").strip()
            job_id = str(item.get("guid") or "").strip()
            url = str(item.get("applicationLink") or "").strip()
            if not title or not company or not job_id or not url or job_id in seen:
                continue
            seen.add(job_id)
            skills = item.get("categories") or []
            if not isinstance(skills, list):
                skills = [str(skills)]
            salary = ""
            low, high = item.get("minSalary"), item.get("maxSalary")
            currency = str(item.get("currency") or "").strip()
            period = str(item.get("salaryPeriod") or "").strip()
            try:
                low_text = f"{float(low):,.0f}" if low is not None else ""
                high_text = f"{float(high):,.0f}" if high is not None else ""
                amount = f"{low_text}{'–' if low_text and high_text else ''}{high_text}"
                salary = " ".join(part for part in (currency, amount, period) if part)
            except (TypeError, ValueError, OverflowError):
                salary = ""
            seniority = item.get("seniority") or []
            if not isinstance(seniority, list):
                seniority = [seniority]
            jobs.append({
                "source": "Himalayas (public remote API)",
                "source_id": job_id,
                # Himalayas pubDate is the last-updated time, not an original posting date.
                "posted_at": "",
                "last_updated_at": _unix_seconds_iso(item.get("pubDate")),
                "title": title,
                "company": company,
                "location": "Remote (India eligibility confirmed by source restrictions)",
                "work_mode": "Remote",
                "employment_type": str(item.get("employmentType") or "Not specified"),
                "experience": ", ".join(str(value) for value in seniority if str(value).strip()),
                "salary": salary,
                "description": clean_html(str(item.get("description") or item.get("excerpt") or "")),
                # API terms require Himalayas' applicationLink for every Apply action.
                "url": url,
                "skills": [str(value).strip() for value in skills if str(value).strip()],
            })
        last_page_had_jobs = bool(page_jobs)
    if page == max_pages and last_page_had_jobs and total_count is not None and records_seen < total_count:
        errors.append("The six-page search limit was reached; some matching listings may not be included.")
    _HIMALAYAS_CACHE[query_key] = (time.monotonic(), jobs, errors)
    return [dict(job) for job in jobs], list(errors)


def fetch_remoteok_jobs(query: str = "") -> list[dict]:
    """Fetch Remote OK roles explicitly eligible in India."""
    query_key = " ".join((query or "").split()).casefold()[:2000]
    cached = _REMOTEOK_CACHE.get(query_key)
    if cached and time.monotonic() - cached[0] < 900:
        return [dict(job) for job in cached[1]]

    payload = _request_json(REMOTEOK_URL)
    if not isinstance(payload, list):
        raise ValueError("Remote OK returned an unexpected response format.")

    query_clauses = []
    for clause in re.split(r"\s+OR\s+", query_key, flags=re.IGNORECASE):
        terms = [term for term in re.findall(r"[a-z0-9+#.]+", clause) if term not in {"and", "or"}]
        if terms:
            query_clauses.append(terms)

    jobs: list[dict] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        title = str(item.get("position") or "").strip()
        company = str(item.get("company") or "").strip()
        job_id = item.get("id")
        if not title or not company or not job_id:
            continue
        raw_location = str(item.get("location") or "").strip()
        geo = raw_location.casefold()
        if not any(region in geo for region in ("india", "bengaluru", "bangalore", "mumbai", "delhi", "hyderabad", "pune", "chennai", "kolkata", "noida", "gurugram", "gurgaon", "ahmedabad", "kochi", "coimbatore")):
            continue
        raw_tags = item.get("tags") or []
        tags = [str(tag).strip() for tag in raw_tags if str(tag).strip()] if isinstance(raw_tags, list) else [part.strip() for part in str(raw_tags).split(",") if part.strip()]
        description = clean_html(str(item.get("description") or ""))
        searchable = " ".join([title, company, *tags, description]).casefold()
        if query_clauses and not any(all(term in searchable for term in clause) for clause in query_clauses):
            continue
        posted_at = _posted_iso(item.get("date"))
        if not posted_at and item.get("epoch"):
            try:
                posted_at = datetime.fromtimestamp(float(item["epoch"]), tz=timezone.utc).isoformat(timespec="seconds")
            except (TypeError, ValueError, OverflowError, OSError):
                posted_at = ""
        salary = ""
        low, high = item.get("salary_min"), item.get("salary_max")
        try:
            low = int(low) if low else 0
            high = int(high) if high else 0
            if low or high:
                salary = f"${low:,}" if low else ""
                if high:
                    salary += f"–${high:,}" if low else f"${high:,}"
                salary += " USD/year"
        except (TypeError, ValueError, OverflowError):
            salary = ""
        jobs.append({
            "source": "Remote OK (public remote feed)",
            "source_id": str(job_id),
            "posted_at": posted_at,
            "title": title,
            "company": company,
            "location": f"Remote ({raw_location})",
            "work_mode": "Remote",
            "employment_type": "Not specified",
            "experience": "",
            "salary": salary,
            "description": description,
            "url": str(item.get("url") or item.get("apply_url") or ""),
            "skills": tags,
        })
    _REMOTEOK_CACHE[query_key] = (time.monotonic(), jobs)
    return [dict(job) for job in jobs]
def _unix_millis_iso(value) -> str:
    try:
        return datetime.fromtimestamp(float(value) / 1000, tz=timezone.utc).isoformat(timespec="seconds") if value else ""
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _fetch_yubhub_jobs_detailed(query: str = "", city: str = "") -> tuple[list[dict], list[str]]:
    """Return YubHub results and counts by failure type for failed detail requests."""
    query_key = " ".join((query or "data analyst").split()).casefold()[:500]
    city_key = "bengaluru" if city.casefold() in {"bangalore", "bengaluru"} else " ".join(city.split()).casefold()[:80]
    cache_key = f"{query_key}|{city_key}"
    cached = _YUBHUB_CACHE.get(cache_key)
    if cached and time.monotonic() - cached[0] < 3600:
        return [dict(job) for job in cached[1]], list(cached[2])

    params = {"q": query_key, "perPage": 20, "sort": "newest"}
    if city_key:
        params["city"] = city_key
    candidates: list[dict] = []
    seen_ids: set[str] = set()
    for page in range(1, 6):
        params["page"] = page
        payload = _request_json(f"{YUBHUB_URL}?{urlencode(params)}")
        search_data = payload.get("data") or {}
        page_jobs = [item for item in search_data.get("jobs", []) if item.get("id")]
        for item in page_jobs:
            job_id = str(item["id"])
            if job_id not in seen_ids:
                seen_ids.add(job_id)
                candidates.append(item)
        if len(page_jobs) < params["perPage"]:
            break

    def load_detail(candidate: dict) -> dict | None:
        detail_payload = _request_json(YUBHUB_DETAIL_URL.format(candidate["id"]))
        detail = detail_payload.get("data") or {}
        if not detail or detail.get("expired_at") or detail.get("is_stale"):
            return None
        title = str(detail.get("title") or candidate.get("title") or "").strip()
        company = str(detail.get("company") or candidate.get("company") or "").strip()
        if not title or not company:
            return None
        raw_skills = detail.get("skills") or {}
        if isinstance(raw_skills, dict):
            skills = [str(value).strip() for key in ("required", "preferred") for value in (raw_skills.get(key) or []) if str(value).strip()]
        elif isinstance(raw_skills, list):
            skills = [str(value).strip() for value in raw_skills if str(value).strip()]
        else:
            skills = []
        description = clean_html(str(detail.get("description") or candidate.get("excerpt") or ""))
        arrangement = str(detail.get("work_arrangement") or candidate.get("work_arrangement") or "").casefold()
        work_mode = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site", "on-site": "On-site"}.get(arrangement, "Not specified")
        employment, _ = _job_type(detail.get("job_type") or detail.get("employment_type"))
        salary = str(detail.get("salary_range") or "").strip()
        if not salary and (detail.get("salary_min") or detail.get("salary_max")):
            low, high = detail.get("salary_min"), detail.get("salary_max")
            currency = detail.get("salary_currency") or ""
            salary = f"{low or ''}{'–' if low and high else ''}{high or ''} {currency} {detail.get('salary_period') or ''}".strip()
        level = str(detail.get("experience_level") or "").strip()
        experience = {"entry": "Entry level", "mid": "Mid-level", "senior": "Senior", "staff": "Staff", "executive": "Executive"}.get(level.casefold(), level)
        return {
            "source": "YubHub (public employer career feed)",
            "source_id": str(detail.get("id") or candidate["id"]),
            "posted_at": _unix_millis_iso(detail.get("posted_at")),
            "title": title,
            "company": company,
            "location": str(detail.get("location") or detail.get("city_display") or candidate.get("location") or ""),
            "work_mode": work_mode,
            "employment_type": employment,
            "experience": experience,
            "salary": salary,
            "description": description,
            "url": str(detail.get("source_url") or candidate.get("source_url") or ""),
            "skills": skills,
        }

    jobs: list[dict] = []
    detail_errors: list[str] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(load_detail, item) for item in candidates]
        for future in as_completed(futures):
            try:
                job = future.result()
                if job:
                    jobs.append(job)
            except Exception as exc:
                detail_errors.append(type(exc).__name__)
    _YUBHUB_CACHE[cache_key] = (time.monotonic(), jobs, detail_errors)
    return [dict(job) for job in jobs], list(detail_errors)


def fetch_yubhub_jobs(query: str = "", city: str = "") -> list[dict]:
    """Backward-compatible list-only wrapper for YubHub career-feed results."""
    jobs, _ = _fetch_yubhub_jobs_detailed(query, city)
    return jobs


def _query_terms(query: str) -> list[str]:
    """Split profile-wide OR queries into distinct provider search terms."""
    terms: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"\s+OR\s+", str(query or ""), flags=re.IGNORECASE):
        term = part.strip().strip('"').strip()
        key = " ".join(term.split()).casefold()
        if key and key not in seen:
            seen.add(key)
            terms.append(" ".join(term.split()))
    return terms


def _dedupe_jobs(jobs: list[dict]) -> list[dict]:
    unique: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for job in jobs:
        key = (str(job.get("source", "")), str(job.get("source_id", "")))
        if key not in seen:
            seen.add(key)
            unique.append(job)
    return unique


def fetch_public_jobs(query: str, city: str = "") -> dict:
    """Fetch profile-wide queries while isolating source and query failures."""
    results = {"Youth4work": [], "Jobicy": [], "Remote OK": [], "Himalayas": [], "YubHub": [], "errors": {}}
    terms = _query_terms(query)
    combined_query = " OR ".join(terms) if terms else query

    youth_jobs: list[dict] = []
    youth_errors: list[Exception] = []
    for term in terms or [query]:
        try:
            youth_jobs.extend(fetch_youth4work_jobs(term, city))
        except Exception as exc:
            youth_errors.append(exc)
    results["Youth4work"] = _dedupe_jobs(youth_jobs)
    if youth_errors:
        results["errors"]["Youth4work"] = (
            f"{len(youth_errors)} of {len(terms or [query])} profile search query/queries failed; "
            f"other results were retained. First error: {youth_errors[0]}"
        )

    jobicy_jobs: list[dict] = []
    jobicy_errors: list[Exception] = []
    for term in terms or [query]:
        try:
            jobicy_jobs.extend(fetch_jobicy_jobs(term))
        except Exception as exc:
            jobicy_errors.append(exc)
    results["Jobicy"] = _dedupe_jobs(jobicy_jobs)
    if jobicy_errors:
        results["errors"]["Jobicy"] = (
            f"{len(jobicy_errors)} of {len(terms or [query])} profile search query/queries failed; "
            f"other results were retained. First error: {jobicy_errors[0]}"
        )

    try:
        results["Remote OK"] = fetch_remoteok_jobs(combined_query)
    except Exception as exc:
        results["errors"]["Remote OK"] = str(exc)

    himalayas_jobs: list[dict] = []
    himalayas_errors: list[str] = []
    for term in terms or [query]:
        try:
            term_jobs, term_errors = _fetch_himalayas_jobs_detailed(term)
            himalayas_jobs.extend(term_jobs)
            himalayas_errors.extend(f"{term}: {error}" for error in term_errors)
        except Exception as exc:
            himalayas_errors.append(f"{term}: {exc}")
    results["Himalayas"] = _dedupe_jobs(himalayas_jobs)
    if himalayas_errors:
        results["errors"]["Himalayas"] = "; ".join(himalayas_errors[:5])
        if len(himalayas_errors) > 5:
            results["errors"]["Himalayas"] += f"; and {len(himalayas_errors) - 5} more issue(s)"

    try:
        results["YubHub"], detail_errors = _fetch_yubhub_jobs_detailed(combined_query, city)
        if detail_errors:
            counts = {name: detail_errors.count(name) for name in sorted(set(detail_errors))}
            summary = ", ".join(f"{count} {name}" for name, count in counts.items())
            results["errors"]["YubHub"] = (
                f"{len(detail_errors)} listing detail request(s) failed ({summary}); "
                f"{len(results['YubHub'])} listing(s) were still received."
            )
    except Exception as exc:
        results["errors"]["YubHub"] = str(exc)
    return results
