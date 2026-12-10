"""Independent resume-to-job skill gap analysis. Does not affect match scoring."""

import re


SKILL_ALIASES = {
    "sql": ("sql", "structured query language"),
    "excel": ("excel", "microsoft excel", "advanced excel"),
    "vlookup": ("vlookup", "xlookup"),
    "pivot tables": ("pivot table", "pivot tables"),
    "python": ("python",),
    "power bi": ("power bi", "powerbi"),
    "tableau": ("tableau",),
    "data analysis": ("data analysis", "data analyst", "data analytics"),
    "data visualization": ("data visualization", "data visualisation"),
    "data quality": ("data quality", "data validation", "quality assurance"),
    "data cleaning": ("data cleaning", "data cleansing"),
    "statistics": ("statistics", "statistical analysis"),
    "machine learning": ("machine learning",),
    "generative ai": ("generative ai", "gen ai"),
    "llm evaluation": ("llm evaluation", "model evaluation"),
    "data annotation": ("data annotation", "annotation"),
    "data curation": ("data curation", "curation"),
    "rlhf": ("rlhf", "reinforcement learning from human feedback"),
    "api": ("api", "apis", "application programming interface"),
    "postman": ("postman",),
    "a/b testing": ("a/b testing", "ab testing", "experimentation"),
    "data modeling": ("data modeling", "data modelling"),
    "powerpoint": ("powerpoint", "microsoft powerpoint"),
    "git": ("git", "github"),
    "aws": ("aws", "amazon web services"),
    "azure": ("azure", "microsoft azure"),
    "communication": ("communication", "verbal communication"),
    "project management": ("project management",),
    "stakeholder management": (
        "stakeholder management",
        "client stakeholder management",
    ),

    # Business analysis and requirements
    "business requirements document": (
        "brd", "business requirements document", "business requirement document",
    ),
    "functional requirements document": (
        "frd", "functional requirements document", "functional requirement document",
    ),
    "user stories": ("user story", "user stories"),
    "acceptance criteria": ("acceptance criteria", "acceptance criterion"),
    "use cases": ("use case", "use cases"),
    "requirements gathering": (
        "requirements gathering", "requirement gathering", "gathering requirements",
    ),
    "requirements analysis": (
        "requirements analysis", "requirement analysis",
    ),
    "requirements documentation": (
        "requirements documentation", "documenting requirements",
    ),
    "process mapping": (
        "process mapping", "process map", "process flows", "process flow",
    ),
    "solution documentation": ("solution documentation",),
    "sdlc": (
        "sdlc", "software development life cycle", "software development lifecycle",
    ),
    "agile": ("agile", "agile methodology", "agile methodologies"),
    "scrum": ("scrum", "scrum framework"),
    "uat": ("uat", "user acceptance testing"),

    # Business analysis and collaboration tools
    "jira": ("jira",),
    "confluence": ("confluence",),
    "miro": ("miro",),
    "figma": ("figma",),
    "power query": ("power query", "microsoft power query"),
    "dax": ("dax",),

    # Data and database concepts
    "etl": ("etl", "extract transform load", "extract, transform, load"),
    "data warehousing": ("data warehousing", "data warehouse", "data warehouses"),
    "database concepts": (
        "database concepts", "database fundamentals",
        "relational database", "relational databases",
    ),
    "data governance": ("data governance",),
    "data storytelling": ("data storytelling",),

    # AI and emerging technology
    "llms": ("llms", "large language models"),
    "ai/ml": ("ai/ml", "artificial intelligence and machine learning"),
    "computer vision": ("computer vision",),
    "wireframing": ("wireframing", "wireframe", "wireframes"),
}

REQUIRED_TERMS = (
    "required", "must-have", "must have", "essential",
    "must possess", "mandatory", "you will need",
    "requirement", "requirements",
    "minimum qualifications", "required qualifications",
    "basic qualifications", "essential qualifications",
)
PREFERRED_TERMS = (
    "preferred", "desirable", "nice to have", "nice-to-have",
    "bonus", "good to have", "good-to-have", "ideally",
    "would be an advantage",
)


def _text(value):
    if value is None:
        return ""
    if isinstance(value, (list, tuple, set)):
        return " ".join(_text(item) for item in value)
    if isinstance(value, dict):
        return " ".join(_text(item) for item in value.values())
    return str(value)


def _contains(text, phrase):
    text = _text(text).casefold()
    phrase = _text(phrase).casefold()
    if not phrase:
        return False
    return bool(re.search(
        r"(?<![a-z0-9])" + re.escape(phrase) + r"(?![a-z0-9])",
        text,
    ))


def normalize_skill(value):
    """Return a canonical skill name, preserving unknown labels."""
    cleaned = " ".join(_text(value).casefold().split())
    cleaned = cleaned.strip(" \t\r\n.,;:")
    for canonical, aliases in SKILL_ALIASES.items():
        if cleaned == canonical or cleaned in aliases:
            return canonical
    return cleaned


def _skill_matches(text, skill):
    canonical = normalize_skill(skill)
    aliases = SKILL_ALIASES.get(canonical, (canonical,))
    return any(_contains(text, alias) for alias in aliases)


def _priority(text):
    """Classify only when the wording clearly establishes a priority."""
    lowered = _text(text).casefold()
    required = any(_contains(lowered, term) for term in REQUIRED_TERMS)
    preferred = any(_contains(lowered, term) for term in PREFERRED_TERMS)

    if required and not preferred:
        return "Required"
    if preferred and not required:
        return "Preferred"
    return "Unclassified"


def extract_job_requirements(job):
    """Extract unique job skills and their evidence-based priority labels."""
    job = job or {}
    description = _text(job.get("description"))
    structured = job.get("skills") or []
    requirements = {}

    def add(skill, context, source):
        canonical = normalize_skill(skill)
        if not canonical:
            return
        priority = _priority(context)
        existing = requirements.get(canonical)
        if existing:
            # Unclassified evidence does not override a clear priority.
            # A genuine Required/Preferred conflict remains unclassified.
            if source not in existing["sources"]:
                existing["sources"].append(source)

            if priority != "Unclassified" and not existing.get("_priority_conflict"):
                current = existing["priority"]
                if current == "Unclassified":
                    existing["priority"] = priority
                elif current != priority:
                    existing["priority"] = "Unclassified"
                    existing["_priority_conflict"] = True
        else:
            requirements[canonical] = {
                "skill": canonical,
                "priority": priority,
                "sources": [source],
                "_priority_conflict": False,
            }

    for item in structured:
        if isinstance(item, dict):
            skill = item.get("skill") or item.get("name") or item.get("title")
            context = " ".join(
                _text(item.get(key))
                for key in ("priority", "type", "description", "requirement")
            )
            if skill:
                add(skill, context, "structured job skills")
        else:
            add(item, "", "structured job skills")

    # Carry clear section-heading priorities forward to skills listed below.
    active_priority = "Unclassified"
    for line in re.split(r"[\n\r]+|(?<=[.!?])\s+", description):
        line_priority = _priority(line)
        matched_skills = [
            canonical
            for canonical, aliases in SKILL_ALIASES.items()
            if any(_contains(line, alias) for alias in aliases)
        ]

        if not matched_skills:
            if line_priority != "Unclassified":
                active_priority = line_priority
            elif line.strip() and len(line.strip()) < 80 and not re.search(r"[.!?;:]$", line.strip()):
                active_priority = "Unclassified"
            continue

        context = line
        if active_priority != "Unclassified":
            context = f"{active_priority} {line}"

        for canonical in matched_skills:
            add(canonical, context, "job description")

    for item in requirements.values():
        item.pop("_priority_conflict", None)

    return sorted(requirements.values(), key=lambda item: (
        {"Required": 0, "Preferred": 1, "Unclassified": 2}[item["priority"]],
        item["skill"],
    ))


def extract_resume_evidence(resume_details):
    """Extract resume evidence without treating profile-only skills as resume proof."""
    details = resume_details or {}
    explicit_skills = details.get("technical_skills") or []
    experience = details.get("work_experience") or []
    projects = details.get("projects") or []

    explicit_text = _text(explicit_skills)
    experience_text = _text(experience)
    project_text = _text(projects)
    resume_text = _text(details.get("resume_text"))

    evidence = {}
    all_text = " ".join(
        (explicit_text, experience_text, project_text, resume_text)
    )

    for canonical in SKILL_ALIASES:
        if _skill_matches(explicit_text, canonical):
            evidence[canonical] = {
                "status": "Detected",
                "source": "Explicit resume skills section",
            }
        elif _skill_matches(experience_text, canonical):
            evidence[canonical] = {
                "status": "Detected",
                "source": "Resume work experience",
            }
        elif _skill_matches(project_text, canonical):
            evidence[canonical] = {
                "status": "Detected",
                "source": "Resume projects",
            }
        elif _skill_matches(resume_text, canonical):
            evidence[canonical] = {
                "status": "Unclear",
                "source": "Other resume text; context needs review",
            }
        else:
            evidence[canonical] = {
                "status": "Not detected",
                "source": "Not found in available resume details",
            }

    # Preserve evidence for unknown skills when they appear in explicit sections.
    for skill in explicit_skills:
        canonical = normalize_skill(skill)
        if canonical and canonical not in evidence:
            evidence[canonical] = {
                "status": "Detected",
                "source": "Explicit resume skills section",
            }

    return evidence


def _analyze(job, resume_details=None, profile=None):
    requirements = extract_job_requirements(job)
    evidence = extract_resume_evidence(resume_details or {})
    profile_skills = {
        normalize_skill(item)
        for item in (profile or {}).get("skills", [])
        if normalize_skill(item)
    }

    results = []
    for requirement in requirements:
        skill = requirement["skill"]
        resume_evidence = evidence.get(skill, {
            "status": "Not detected",
            "source": "Not found in available resume details",
        })
        results.append({
            **requirement,
            "resume_status": resume_evidence["status"],
            "resume_source": resume_evidence["source"],
            "profile_listed": skill in profile_skills,
        })

    required = [item for item in results if item["priority"] == "Required"]
    detected_required = sum(
        item["resume_status"] == "Detected" for item in required
    )
    coverage = (
        round(detected_required / len(required) * 100)
        if required else None
    )

    return {
        "requirements": results,
        "required_count": len(required),
        "required_detected": detected_required,
        "required_coverage": coverage,
        "coverage_label": (
            f"{coverage}%"
            if coverage is not None else "Insufficient job data"
        ),
        "required_gaps": [
            item for item in required
            if item["resume_status"] == "Not detected"
        ],
        "unclear_required": [
            item for item in required
            if item["resume_status"] == "Unclear"
        ],
        "preferred": [
            item for item in results if item["priority"] == "Preferred"
        ],
        "unclassified": [
            item for item in results if item["priority"] == "Unclassified"
        ],
    }


def analyze_job_skill_gaps(job, resume_details=None, profile=None):
    """Analyze one job against confirmed resume details and optional profile skills."""
    return _analyze(job, resume_details, profile)


def analyze_overall_skill_gaps(jobs, resume_details=None, profile=None):
    """Summarize recurring requirements across multiple jobs."""
    analyses = [
        analyze_job_skill_gaps(job, resume_details, profile)
        for job in (jobs or [])
    ]
    counts = {}
    for analysis in analyses:
        for item in analysis["requirements"]:
            key = item["skill"]
            entry = counts.setdefault(key, {
                "skill": key,
                "required_in": 0,
                "preferred_in": 0,
                "detected_in_resume": 0,
                "not_detected_in_resume": 0,
                "unclear_in_resume": 0,
            })
            if item["priority"] == "Required":
                entry["required_in"] += 1
            elif item["priority"] == "Preferred":
                entry["preferred_in"] += 1

            status_key = {
                "Detected": "detected_in_resume",
                "Not detected": "not_detected_in_resume",
                "Unclear": "unclear_in_resume",
            }[item["resume_status"]]
            entry[status_key] += 1

    return {
        "jobs_analyzed": len(analyses),
        "skills": sorted(
            counts.values(),
            key=lambda item: (
                -item["required_in"],
                -item["not_detected_in_resume"],
                item["skill"],
            ),
        ),
        "analyses": analyses,
    }
