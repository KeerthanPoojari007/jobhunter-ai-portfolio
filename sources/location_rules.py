import re


def _has_location_term(location: str, terms: tuple[str, ...]) -> bool:
    """Match complete location terms, not accidental substrings."""
    return any(
        re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", location)
        for term in terms
    )


def india_bengaluru_eligible(job: dict) -> bool:
    """Allow Bengaluru onsite/hybrid jobs and India-eligible remote jobs only."""
    location = str(job.get("location") or "").casefold()
    mode = str(job.get("work_mode") or "").casefold()

    bengaluru_terms = ("bengaluru", "bangalore")
    india_terms = (
        "india", "bengaluru", "bangalore", "mumbai", "delhi",
        "hyderabad", "pune", "chennai", "kolkata", "noida",
        "gurugram", "gurgaon", "ahmedabad", "kochi", "coimbatore",
    )

    if "hybrid" in mode or "hybrid" in location:
        return _has_location_term(location, bengaluru_terms)

    if "remote" in mode or "remote" in location:
        return _has_location_term(location, india_terms)

    return _has_location_term(location, bengaluru_terms)


def workday_bengaluru_eligible(job: dict) -> bool:
    """Accept Bengaluru onsite/hybrid jobs and India-eligible remote Workday jobs."""
    location = str(job.get("location") or "").casefold()
    mode = str(job.get("work_mode") or "").casefold()

    if not location:
        return False

    india_terms = (
        "india", "bengaluru", "bangalore", "mumbai", "delhi",
        "hyderabad", "pune", "chennai", "kolkata", "noida",
        "gurugram", "gurgaon", "ahmedabad", "kochi", "coimbatore",
    )

    if "remote" in mode or "remote" in location:
        return _has_location_term(location, india_terms)

    bengaluru_terms = ("bengaluru", "bangalore")
    other_indian_cities = (
        "mumbai", "delhi", "hyderabad", "pune", "chennai",
        "kolkata", "noida", "gurugram", "gurgaon",
        "ahmedabad", "kochi", "coimbatore",
    )

    has_bengaluru = _has_location_term(location, bengaluru_terms)
    has_other_city = _has_location_term(location, other_indian_cities)

    return has_bengaluru and not has_other_city
