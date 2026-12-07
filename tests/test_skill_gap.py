from matching.skill_gap import (
    normalize_skill,
    extract_job_requirements,
    extract_resume_evidence,
    analyze_job_skill_gaps,
    analyze_overall_skill_gaps,
)


def test_skill_normalization_and_aliases():
    assert normalize_skill("PowerBI") == "power bi"
    assert normalize_skill("Microsoft Excel") == "excel"
    assert normalize_skill("Data Modelling") == "data modeling"
    assert normalize_skill("RLHF") == "rlhf"
    assert normalize_skill("  Python  ") == "python"


def test_job_requirement_priority_classification():
    job = {
        "skills": ["SQL", "Python", "Tableau"],
        "description": (
            "SQL is required for this role.\n"
            "Python is preferred.\n"
            "Experience with Tableau is useful."
        ),
    }

    requirements = {
        item["skill"]: item["priority"]
        for item in extract_job_requirements(job)
    }

    assert requirements["sql"] == "Required"
    assert requirements["python"] == "Preferred"
    assert requirements["tableau"] == "Unclassified"


def test_structured_requirement_priority():
    job = {
        "skills": [
            {"skill": "SQL", "priority": "mandatory"},
            {"skill": "Excel", "priority": "nice to have"},
        ]
    }

    requirements = {
        item["skill"]: item["priority"]
        for item in extract_job_requirements(job)
    }

    assert requirements["sql"] == "Required"
    assert requirements["excel"] == "Preferred"


def test_conflicting_priority_is_unclassified():
    job = {
        "skills": ["Python"],
        "description": (
            "Python is required for this role.\n"
            "Python is also preferred."
        ),
    }

    requirements = extract_job_requirements(job)
    python = next(item for item in requirements if item["skill"] == "python")

    assert python["priority"] == "Unclassified"


def test_resume_evidence_from_explicit_skills():
    evidence = extract_resume_evidence({
        "technical_skills": ["Python", "Microsoft Excel"],
    })

    assert evidence["python"]["status"] == "Detected"
    assert evidence["python"]["source"] == "Explicit resume skills section"
    assert evidence["excel"]["status"] == "Detected"


def test_resume_evidence_from_experience_and_projects():
    evidence = extract_resume_evidence({
        "work_experience": [
            {
                "job_title": "Data Analyst",
                "responsibilities": ["Used SQL for data validation"],
            }
        ],
        "projects": [
            {
                "name": "Analytics Dashboard",
                "details": "Built a dashboard using Power BI",
            }
        ],
    })

    assert evidence["sql"]["status"] == "Detected"
    assert evidence["sql"]["source"] == "Resume work experience"
    assert evidence["power bi"]["status"] == "Detected"
    assert evidence["power bi"]["source"] == "Resume projects"


def test_other_resume_text_is_unclear():
    evidence = extract_resume_evidence({
        "resume_text": "Interested in learning Python and Tableau."
    })

    assert evidence["python"]["status"] == "Unclear"
    assert evidence["tableau"]["status"] == "Unclear"


def test_missing_resume_skill_is_not_detected():
    evidence = extract_resume_evidence({
        "technical_skills": ["Excel"],
        "work_experience": [],
        "projects": [],
    })

    assert evidence["python"]["status"] == "Not detected"
    assert evidence["excel"]["status"] == "Detected"


def test_required_coverage_counts_only_detected_skills():
    job = {
        "skills": ["Python", "SQL", "Excel"],
        "description": (
            "Python is required.\n"
            "SQL is required.\n"
            "Excel is required."
        ),
    }
    resume = {
        "technical_skills": ["Python"],
        "resume_text": "Some experience with SQL.",
    }

    result = analyze_job_skill_gaps(job, resume)

    assert result["required_count"] == 3
    assert result["required_detected"] == 1
    assert result["required_coverage"] == 33
    assert result["required_gaps"][0]["skill"] == "excel"
    assert len(result["unclear_required"]) == 1


def test_no_required_skills_returns_insufficient_data():
    result = analyze_job_skill_gaps(
        {"skills": ["Python", "Excel"]},
        {"technical_skills": ["Python"]},
    )

    assert result["required_count"] == 0
    assert result["required_coverage"] is None
    assert result["coverage_label"] == "Insufficient job data"


def test_profile_skill_does_not_become_resume_evidence():
    result = analyze_job_skill_gaps(
        {
            "skills": ["Python"],
            "description": "Python is required.",
        },
        {"technical_skills": []},
        {"skills": ["Python"]},
    )

    python = result["requirements"][0]

    assert python["resume_status"] == "Not detected"
    assert python["profile_listed"] is True
    assert result["required_coverage"] == 0


def test_overall_analysis_counts_recurring_gaps():
    jobs = [
        {
            "skills": ["Python", "SQL"],
            "description": "Python is required. SQL is required.",
        },
        {
            "skills": ["Python", "Excel"],
            "description": "Python is required. Excel is required.",
        },
    ]

    result = analyze_overall_skill_gaps(
        jobs,
        {"technical_skills": ["Excel"]},
    )

    assert result["jobs_analyzed"] == 2

    skills = {item["skill"]: item for item in result["skills"]}

    assert skills["python"]["required_in"] == 2
    assert skills["python"]["not_detected_in_resume"] == 2
    assert skills["excel"]["detected_in_resume"] == 1
