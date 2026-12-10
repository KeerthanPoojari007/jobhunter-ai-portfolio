"""Public Workday career-board adapter.

Only verified, publicly accessible tenant configurations belong here.
Respect rate limits and access restrictions; never bypass HTTP errors.
"""

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


WORKDAY_BOARDS = {
    "PwC": {
        "company": "PwC",
        "endpoint": "https://pwc.wd3.myworkdayjobs.com/wday/cxs/pwc/crm_experienced_careers_site/jobs",
        "base_url": "https://pwc.wd3.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    },
    "Accenture": {
        "company": "Accenture",
        "endpoint": "https://accenture.wd103.myworkdayjobs.com/wday/cxs/accenture/AccentureCareers/jobs",
        "base_url": "https://accenture.wd103.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    },
    "S&P Global": {
        "company": "S&P Global",
        "endpoint": "https://spgi.wd5.myworkdayjobs.com/wday/cxs/spgi/SPGI_Careers/jobs",
        "base_url": "https://spgi.wd5.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    },
    "Cisco": {
        "company": "Cisco",
        "endpoint": "https://cisco.wd5.myworkdayjobs.com/wday/cxs/cisco/Cisco_Careers/jobs",
        "base_url": "https://cisco.wd5.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    },
    "IQVIA": {
        "company": "IQVIA",
        "endpoint": "https://iqvia.wd1.myworkdayjobs.com/wday/cxs/iqvia/IQVIA/jobs",
        "base_url": "https://iqvia.wd1.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    },
    "Target": {
        "company": "Target",
        "endpoint": "https://target.wd5.myworkdayjobs.com/wday/cxs/target/targetcareers/jobs",
        "base_url": "https://target.wd5.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    },
    "Chevron": {
        "company": "Chevron",
        "endpoint": "https://chevron.wd5.myworkdayjobs.com/wday/cxs/chevron/jobs/jobs",
        "base_url": "https://chevron.wd5.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    },
    "Kyndryl": {
        "company": "Kyndryl",
        "endpoint": "https://kyndryl.wd5.myworkdayjobs.com/wday/cxs/kyndryl/kyndrylprofessionalcareers/jobs",
        "base_url": "https://kyndryl.wd5.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    },
    "RSM": {
        "company": "RSM",
        "endpoint": "https://rsm.wd1.myworkdayjobs.com/wday/cxs/rsm/RSMCareers/jobs",
        "base_url": "https://rsm.wd1.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    },
}

ROLE_TERMS = (
    "data analyst",
    "business analyst",
    "data associate",
    "data quality",
    "quality analyst",
    "quality assurance",
    "research analyst",
    "operations analyst",
    "data scientist",
    "evaluation",
    "ai trainer",
    "data curation",
    "content analyst",
)


def _fetch_board(board, offset=0):
    """Fetch one public Workday board with diagnostic HTTP errors."""
    payload = {
        "appliedFacets": {},
        "limit": board["limit"],
        "offset": offset,
        "searchText": board["search_text"],
    }

    request = Request(
        board["endpoint"],
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; JobHunterAI/1.0)",
            "Accept": "application/json",
            "Content-Type": "application/json",
        },
        method="POST",
    )

    try:
        with urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))

    except HTTPError as exc:
        if exc.code == 429:
            raise RuntimeError(
                "Workday rate limit reached (HTTP 429). No retry attempted."
            ) from exc

        try:
            body = json.loads(
                exc.read().decode("utf-8", errors="replace")
            )
            error_code = body.get("errorCode", "Unknown")
            case_id = body.get("errorCaseId", "Unavailable")
            message = body.get("message") or "No additional details"
        except (ValueError, AttributeError):
            error_code = "Unknown"
            case_id = "Unavailable"
            message = "Unable to parse error response"

        raise RuntimeError(
            f"Workday HTTP {exc.code}; "
            f"errorCode={error_code}; "
            f"caseId={case_id}; "
            f"message={message}"
        ) from exc

    except URLError as exc:
        raise RuntimeError(
            f"Workday connection failed: {exc}"
        ) from exc

    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError(
            f"Workday returned an invalid JSON response: {exc}"
        ) from exc


def _is_relevant(title):
    title = (title or "").casefold()
    return any(term in title for term in ROLE_TERMS)


def _normalise_job(item, board):
    title = str(item.get("title") or "").strip()
    location = str(item.get("locationsText") or "").strip()
    external_path = str(item.get("externalPath") or "").strip()

    if not title or not external_path or not _is_relevant(title):
        return None

    # Accept only URLs belonging to the configured Workday tenant.
    base_url = board["base_url"].rstrip("/")
    base_host = urlsplit(base_url).netloc.casefold()

    if external_path.startswith("/") and not external_path.startswith("//"):
        if "\\" in external_path:
            return None
        job_url = base_url + external_path

    elif external_path.startswith("https://"):
        parsed_url = urlsplit(external_path)

        if parsed_url.netloc.casefold() != base_host:
            return None

        job_url = external_path

    else:
        return None


    return {
        "source": f"Workday ({board['company']})",
        "source_id": external_path,
        "title": title,
        "company": board["company"],
        "location": location,
        "work_mode": "Not specified",
        "employment_type": str(item.get("timeType") or "Not specified"),
        "experience": "",
        "salary": "",
        "description": "",
        "skills": [],
        "url": job_url,
        "posted_at": "",
        "last_updated_at": "",
    }


def fetch_workday_jobs_detailed():
    """Fetch each Workday board independently, with bounded pagination."""
    jobs_by_source = {}
    errors = {}

    for board_name, board in WORKDAY_BOARDS.items():
        source_name = f"Workday ({board_name})"

        try:
            page_size = int(board["limit"])
            if page_size <= 0:
                raise ValueError("Workday page limit must be positive.")

            max_pages = max(1, 150 // page_size)
            jobs = []
            seen_ids = set()

            for page in range(max_pages):
                offset = page * page_size
                data = _fetch_board(board, offset=offset)
                postings = data.get("jobPostings") or []

                if not isinstance(postings, list):
                    raise ValueError("Workday response jobPostings is not a list.")

                for item in postings:
                    if not isinstance(item, dict):
                        continue

                    job = _normalise_job(item, board)
                    if job and job["source_id"] not in seen_ids:
                        seen_ids.add(job["source_id"])
                        jobs.append(job)

                if len(postings) < page_size:
                    break

            jobs_by_source[source_name] = jobs

        except Exception as exc:
            jobs_by_source[source_name] = []
            errors[source_name] = str(exc)

    return {
        "jobs_by_source": jobs_by_source,
        "errors": errors,
    }

def fetch_workday_jobs():
    """Backward-compatible flat list."""
    result = fetch_workday_jobs_detailed()
    return [
        job
        for source_jobs in result["jobs_by_source"].values()
        for job in source_jobs
    ]
