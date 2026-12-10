
"""Transparent, local job matching with explainable score breakdowns."""
from __future__ import annotations

import re
from typing import Any


WEIGHTS = {
    "skills": 40,
    "role": 25,
    "experience": 20,
    "location": 15,
}

ALIASES = {
    "powerbi": "power bi",
    "ms excel": "excel",
    "microsoft excel": "excel",
    "microsoft power bi": "power bi",
    "structured query language": "sql",
    "postgres": "postgresql",
    "py": "python",
    "generative ai": "gen ai",
    "large language models": "llm",
    "large language model": "llm",
    "quality assurance": "data quality",
    "data validation": "data quality",
}


def _normalise(value: Any) -> str:
    text = str(value or "").casefold().strip()
    text = re.sub(r"[^a-z0-9+#. ]+", " ", text)
    text = re.sub(r"\s+", " ", text)
    return ALIASES.get(text.replace(" ", ""), text)


def _items(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple, set)):
        result = []
        for item in value:
            if isinstance(item, dict):
                item = item.get("name") or item.get("skill") or item.get("title") or ""
            if str(item).strip():
                result.append(str(item).strip())
        return result
    return []


def _tokens(text: str) -> set[str]:
    return {
        word.casefold()
        for word in re.findall(r"[a-zA-Z0-9+#.]+", text)
        if len(word) > 1
    }


def _profile_skills(
    profile: dict[str, Any],
    resume_details: dict[str, Any] | None = None,
) -> set[str]:
    entries = _items(profile.get("skills", []))
    if resume_details:
        entries.extend(_items(resume_details.get("technical_skills", [])))

    stop = {"data", "analytics", "analytic", "tools", "programming", "advanced", "basic", "ai", "power", "bi", "table", "pivot"}
    result: set[str] = set()
    for entry in entries:
        for part in re.split(r"[,;\n|:/]", entry):
            part = part.strip()
            if not part:
                continue
            normalized = _normalise(part)
            if normalized not in stop:
                result.add(normalized)
            result.update(token for token in _tokens(part) if token not in stop)
    return result


def _role_tokens(profile: dict[str, Any], resume_details: dict[str, Any] | None) -> set[str]:
    roles = _items(profile.get("target_roles", []))
    if resume_details:
        roles.extend(_items(resume_details.get("target_job_roles", [])))
        roles.extend(
            str(item.get("job_title", ""))
            for item in resume_details.get("work_experience", [])
            if isinstance(item, dict)
        )
    ignored = {"data", "practice", "intern", "senior", "junior", "associate", "and", "the"}
    return set().union(*(_tokens(role) for role in roles)) - ignored if roles else set()


def _contains_phrase(text: str, phrase: str) -> bool:
    normalized_text = re.sub(r"[^a-z0-9+#. ]+", " ", text.casefold())
    normalized_phrase = re.sub(r"[^a-z0-9+#. ]+", " ", phrase.casefold()).strip()
    if not normalized_phrase:
        return False
    return bool(re.search(r"(?<![a-z0-9])" + re.escape(normalized_phrase) + r"(?![a-z0-9])", normalized_text))


def _experience_years(value: Any) -> tuple[float, float] | None:
    text = str(value or "").casefold()
    # Repair common UTF-8/Windows mojibake from profile values such as
    # ``1â€“3 years`` before parsing the numeric range.
    text = (
        text.replace("â€“", "-")
        .replace("â€”", "-")
        .replace("âˆ’", "-")
        .replace("–", "-")
        .replace("—", "-")
        .replace("−", "-")
    )

    if not text.strip():
        return None

    if any(word in text for word in ("fresher", "entry level", "entry-level", "no experience")):
        return (0, 2)

    numbers = [
        float(number)
        for number in re.findall(r"\d+(?:\.\d+)?", text)
    ]

    if not numbers:
        return None

    if len(numbers) >= 2 and any(word in text for word in ("-", "to", "–")):
        return (numbers[0], numbers[1])

    if "+" in text or "above" in text or "minimum" in text or "at least" in text:
        return (numbers[0], 99)

    return (0, numbers[0])


def _experience_score(
    job_experience: Any,
    profile_experience: Any,
) -> float | None:
    job_range = _experience_years(job_experience)
    profile_range = _experience_years(profile_experience)

    if not job_range or not profile_range:
        return None

    job_min, job_max = job_range
    profile_min, profile_max = profile_range

    if profile_max >= job_min and profile_min <= job_max:
        return 100.0

    if profile_max < job_min:
        gap = job_min - profile_max
    else:
        gap = profile_min - job_max

    # A year-range gap is a meaningful eligibility mismatch. Penalize it
    # enough to affect ranking while retaining a graded estimate.
    return max(0.0, 100.0 - gap * 40)


def _job_experience_requirement(job: dict[str, Any]) -> Any:
    direct = str(job.get("experience") or "").strip()
    if direct and _experience_years(direct):
        return direct
    description = str(job.get("description") or "")
    pattern = re.compile(
        r"(?<![a-z0-9])(?:at least\s+|minimum(?: of)?\s+)?"
        r"(\d+(?:\.\d+)?\s*(?:[-–]\s*\d+(?:\.\d+)?|to\s+\d+(?:\.\d+)?|\+)?\s*years?"
        r"(?:\s+of\s+(?:relevant\s+|professional\s+|work\s+)?experience)?)",
        re.IGNORECASE,
    )
    matches = list(pattern.finditer(description))
    contextual_matches = []
    for match in matches:
        before = description[max(0, match.start() - 40):match.start()].casefold()
        after = description[match.end():match.end() + 55].casefold()
        has_experience_context = (
            "experience" in before
            or "experience" in match.group().casefold()
            or "experience" in after
        )
        has_requirement_context = any(
            cue in before for cue in ("required", "requirement", "qualification", "experience:")
        )
        if has_experience_context or has_requirement_context:
            # Prefer an explicit experience requirement over unrelated company
            # history such as “15 years of implementation experience”.
            priority = (int(has_experience_context), int(has_requirement_context), match.start())
            contextual_matches.append((priority, match))
    if contextual_matches:
        match = max(contextual_matches, key=lambda item: item[0])[1]
        # Keep explicit minimum cues (e.g. “at least” / “minimum of”) so a
        # lower profile range is not misread as an upper-bound range.
        return match.group(0)
    return direct


def _meets_experience_minimum(job_experience: Any, profile_experience: Any) -> bool | None:
    job_range = _experience_years(job_experience)
    profile_range = _experience_years(profile_experience)
    if not job_range or not profile_range:
        return None
    return profile_range[1] >= job_range[0]


def _location_score(
    job: dict[str, Any],
    profile: dict[str, Any],
) -> float | None:
    preferred = [_normalise(item) for item in _items(profile.get("locations", []))]
    job_location = _normalise(job.get("location", ""))

    if not preferred or not job_location:
        return None

    if any(place in job_location or job_location in place for place in preferred):
        return 100.0

    # A remote listing can be considered location-flexible.
    if "remote" in job_location or "remote" in str(job.get("work_mode", "")).casefold():
        return 100.0

    return 0.0


def _role_title_fit(role_names: list[str], title: str) -> tuple[int, set[str]]:
    """Score the best target-title overlap without rewarding unrelated shared words."""
    modifiers = {
        "the", "and", "for", "with", "senior", "junior", "associate",
        "intern", "entry", "level", "mid", "ii", "iii",
    }
    title_tokens = _tokens(title) - modifiers
    best_score = 0
    best_matches: set[str] = set()
    if not title_tokens:
        return best_score, best_matches

    for role in role_names:
        role_tokens = _tokens(role) - modifiers
        if not role_tokens:
            continue
        overlap = role_tokens & title_tokens
        if not overlap:
            continue
        union = role_tokens | title_tokens
        score = round(100 * len(overlap) / len(union))
        if score > best_score:
            best_score = score
            best_matches = overlap
    return best_score, best_matches


def score_job(
    job: dict[str, Any],
    profile: dict[str, Any],
    resume_details: dict[str, Any] | None = None,
) -> int:
    return _score_breakdown(job, profile, resume_details)["match_score"]


def _resume_corpus(profile: dict[str, Any], resume_details: dict[str, Any] | None) -> str:
    """Collect searchable evidence from the complete locally stored resume/profile."""
    parts: list[str] = []
    for key in ("resume_text", "skills", "target_roles", "experience_level"):
        parts.extend(_items(profile.get(key, [])))
    def collect(value: Any) -> None:
        if isinstance(value, dict):
            for child in value.values(): collect(child)
        elif isinstance(value, (list, tuple, set)):
            for child in value: collect(child)
        elif value is not None:
            parts.append(str(value))
    if resume_details:
        collect(resume_details)
    return " ".join(parts).casefold()


# Canonical job requirement labels and common wording variants. Matching remains
# local and deterministic; unknown explicit skills from a job feed are retained.
REQUIREMENT_TERMS = {
    "sql": ("sql", "structured query language"),
    "excel": ("excel", "microsoft excel", "advanced excel"),
    "vlookup": ("vlookup", "xlookup"),
    "pivot tables": ("pivot table", "pivot tables"),
    "python": ("python",),
    "power bi": ("power bi", "powerbi"),
    "tableau": ("tableau",),
    "data analysis": ("data analysis", "data analyst", "data analytics", "analytics"),
    "data visualization": ("data visualization", "data visualisation", "visualization", "visualisation"),
    "data quality": ("data quality", "data validation", "quality assurance"),
    "data cleaning": ("data cleaning", "data cleansing"),
    "statistics": ("statistics", "statistical analysis", "statistical"),
    "machine learning": ("machine learning", " ml "),
    "generative ai": ("generative ai", "gen ai"),
    "llm evaluation": ("llm evaluation", "llm evaluation", "model evaluation", "evaluation of llm"),
    "data annotation": ("data annotation", "ai data annotation", "annotation"),
    "data curation": ("data curation", "curation"),
    "rlhf": ("rlhf", "reinforcement learning from human feedback"),
    "api": ("api", "apis", "application programming interface"),
    "postman": ("postman",),
    "a/b testing": ("a/b testing", "ab testing", "experimentation"),
    "data modeling": ("data modeling", "data modelling"),
}


def _job_requirements(job: dict[str, Any], job_text: str) -> set[str]:
    requirements: set[str] = set()
    for canonical, variants in REQUIREMENT_TERMS.items():
        if any(_contains_phrase(job_text, variant.strip()) for variant in variants):
            requirements.add(canonical)
    for skill in _items(job.get("skills", [])):
        normalized = _normalise(skill)
        if normalized:
            canonical = next((name for name, variants in REQUIREMENT_TERMS.items()
                              if normalized == name or any(_normalise(v.strip()) == normalized for v in variants)), normalized)
            requirements.add(canonical)
    return requirements


def _resume_has_requirement(corpus: str, requirement: str) -> bool:
    variants = REQUIREMENT_TERMS.get(requirement, (requirement,))
    return any(_contains_phrase(corpus, variant.strip()) for variant in variants)


def _score_breakdown(
    job: dict[str, Any],
    profile: dict[str, Any],
    resume_details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    title = str(job.get("title", ""))
    description = str(job.get("description", ""))
    job_text = " ".join((description, " ".join(_items(job.get("skills", [])))))
    resume_text = _resume_corpus(profile, resume_details)

    requirements = _job_requirements(job, job_text)
    matching_skills = sorted(
        req for req in requirements if _resume_has_requirement(resume_text, req)
    )
    missing_skills = sorted(requirements - set(matching_skills))

    breakdown: dict[str, int] = {}
    weighted_total = 0.0
    available_weight = 0.0

    if requirements:
        skill_score = 100.0 * len(matching_skills) / len(requirements)
        breakdown["skills"] = round(skill_score)
        weighted_total += skill_score * WEIGHTS["skills"]
        available_weight += WEIGHTS["skills"]

    role_names = _items(profile.get("target_roles", []))
    if resume_details:
        role_names.extend(_items(resume_details.get("target_job_roles", [])))
        role_names.extend(
            str(item.get("job_title", ""))
            for item in resume_details.get("work_experience", [])
            if isinstance(item, dict)
        )

    if role_names and title.strip():
        role_score, role_matches = _role_title_fit(role_names, title)
        breakdown["role"] = role_score
        weighted_total += role_score * WEIGHTS["role"]
        available_weight += WEIGHTS["role"]
    else:
        role_matches = set()

    experience_requirement = _job_experience_requirement(job)
    has_requirement_evidence = bool(requirements or experience_requirement)
    experience_score = _experience_score(
        experience_requirement, profile.get("experience_level")
    )
    experience_fit = _meets_experience_minimum(
        experience_requirement, profile.get("experience_level")
    )
    if experience_score is not None:
        breakdown["experience"] = round(experience_score)
        weighted_total += experience_score * WEIGHTS["experience"]
        available_weight += WEIGHTS["experience"]

    location_score = _location_score(job, profile)
    if location_score is not None:
        breakdown["location"] = round(location_score)
        weighted_total += location_score * WEIGHTS["location"]
        available_weight += WEIGHTS["location"]

    final_score = round(weighted_total / available_weight) if available_weight else 0

    explanations = []
    if requirements:
        explanations.append(
            f"Resume covers {len(matching_skills)} of {len(requirements)} identified job requirements."
        )
    if role_matches:
        explanations.append("Related title evidence: " + ", ".join(sorted(role_matches)) + ".")
    if experience_fit is False:
        explanations.append("The stated experience minimum is above your profile range.")
    if not requirements:
        explanations.append(
            "The job description did not contain enough recognized requirements for a strong percentage estimate."
        )
    if not explanations:
        explanations.append("The match uses the available job and profile information.")

    return {
        "match_score": final_score,
        "match_information_status": (
            "available" if has_requirement_evidence else "insufficient"
        ),
        "matching_skills": matching_skills,
        "missing_skills": missing_skills,
        "experience_fit": experience_fit,
        "score_breakdown": breakdown,
        "match_explanation": " ".join(explanations),
        "background_fit": bool(
            requirements and len(matching_skills) >= 2 and final_score >= 50
        ),
    }

def rank_jobs(
    jobs: list[dict[str, Any]],
    profile: dict[str, Any],
    resume_details: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    ranked = []

    for job in jobs:
        details = _score_breakdown(job, profile, resume_details)
        ranked.append({**job, **details})

    return sorted(
        ranked,
        key=lambda job: (
            job["match_score"],
            job.get("created_at", ""),
        ),
        reverse=True,
    )
