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
        "endpoint": (
            "https://pwc.wd3.myworkdayjobs.com/"
            "wday/cxs/pwc/crm_experienced_careers_site/jobs"
        ),
        "base_url": "https://pwc.wd3.myworkdayjobs.com",
        "search_text": "analyst",
        "limit": 50,
    }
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


def _fetch_board(board):
    """Fetch one public Workday board without retrying rate-limit errors."""
    payload = {
        "appliedFacets": {},
        "limit": board["limit"],
        "offset": 0,
        "searchText": board["search_text"],
    }

    request = Request(
        board["endpoint"],
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "User-Agent": "JobHunterAI/1.0",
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
                "Workday rate limit reached (HTTP 429). "
                "No retry was attempted."
            ) from exc
        raise RuntimeError(
            f"Workday returned HTTP {exc.code}."
        ) from exc
    except URLError as exc:
        raise RuntimeError(f"Workday connection failed: {exc}") from exc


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
    """Fetch configured Workday boards independently."""
    jobs_by_source = {}
    errors = {}

    for board_name, board in WORKDAY_BOARDS.items():
        source_name = f"Workday ({board_name})"

        try:
            data = _fetch_board(board)
            postings = data.get("jobPostings") or []

            jobs = []
            for item in postings:
                job = _normalise_job(item, board)
                if job:
                    jobs.append(job)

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
