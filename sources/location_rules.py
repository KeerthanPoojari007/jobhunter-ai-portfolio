def india_bengaluru_eligible(job: dict) -> bool:
    """Allow Bengaluru onsite/hybrid jobs and India-eligible remote jobs only."""
    location = str(job.get("location") or "").casefold()
    mode = str(job.get("work_mode") or "").casefold()

    bengaluru_terms = ("bengaluru", "bangalore")
    india_terms = (
        "india", "bengaluru", "bangalore", "mumbai", "delhi",
        "hyderabad", "pune", "chennai", "kolkata", "noida",
        "gurugram", "gurgaon", "ahmedabad", "kochi", "coimbatore"
    )

    if "hybrid" in mode or "hybrid" in location:
        return any(term in location for term in bengaluru_terms)

    if "remote" in mode or "remote" in location:
        return any(term in location for term in india_terms)

    return any(term in location for term in bengaluru_terms)


def workday_bengaluru_eligible(job: dict) -> bool:
    """Conservatively accept Bengaluru-only or India-eligible remote Workday jobs."""
    location = str(job.get("location") or "").casefold()
    mode = str(job.get("work_mode") or "").casefold()

    if not location:
        return False

    if "remote" in mode or "remote" in location:
        return "remote" in location and "india" in location

    bengaluru_terms = ("bengaluru", "bangalore")
    other_indian_cities = (
        "mumbai", "delhi", "hyderabad", "pune", "chennai",
        "kolkata", "noida", "gurugram", "gurgaon",
        "ahmedabad", "kochi", "coimbatore",
    )

    has_bengaluru = any(term in location for term in bengaluru_terms)
    has_other_city = any(term in location for term in other_indian_cities)

    return has_bengaluru and not has_other_city
