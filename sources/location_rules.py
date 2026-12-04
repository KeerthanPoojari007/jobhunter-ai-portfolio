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
