import base64

from sources.gmail_alerts import _extract_jobs, _message_text


def test_extracts_multiple_companies_and_correct_fields():
    sample = """
Principal Product Manager
Microsoft
Bengaluru, Karnataka, India
Hybrid
View job: https://www.linkedin.com/comm/jobs/view/4491111111/?trackingId=test
---------------------------------------------------------
Business Analyst
Amazon
Bengaluru, Karnataka, India
Full-time
View job: https://www.linkedin.com/comm/jobs/view/4492222222/?trackingId=test
"""
    jobs = _extract_jobs(sample, "2026-12-08T10:00:00+00:00")

    assert len(jobs) == 2
    assert (jobs[0]["title"], jobs[0]["company"]) == (
        "Principal Product Manager", "Microsoft"
    )
    assert (jobs[1]["title"], jobs[1]["company"]) == (
        "Business Analyst", "Amazon"
    )
    assert all(job["location"] == "Bengaluru, Karnataka, India" for job in jobs)


def test_removes_duplicates_and_tracking_parameters():
    sample = """
Data Analyst
Google
Bengaluru, Karnataka, India
View job: https://www.linkedin.com/comm/jobs/view/4493333333/?trackingId=first

Data Analyst
Google
Bengaluru, Karnataka, India
View job: https://www.linkedin.com/comm/jobs/view/4493333333/?trackingId=second
"""
    jobs = _extract_jobs(sample, "2026-12-08T10:00:00+00:00")

    assert len(jobs) == 1
    assert jobs[0]["url"] == "https://www.linkedin.com/comm/jobs/view/4493333333"


def test_decodes_plain_text_gmail_payload():
    body = "Data Analyst\nGoogle\nBengaluru"
    encoded = base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")

    payload = {
        "mimeType": "text/plain",
        "body": {"data": encoded},
    }

    assert _message_text(payload) == body


def test_returns_empty_when_no_linkedin_job_url():
    jobs = _extract_jobs(
        "This is a LinkedIn alert but contains no job link.",
        "2026-12-08T10:00:00+00:00",
    )
    assert jobs == []

def test_excludes_linkedin_networking_recommendations():
    sample = """
Accenture in India
Bengaluru
1 connection
View job: https://www.linkedin.com/jobs/view/4495555551

Data Analyst
Google
Bengaluru, Karnataka, India
View job: https://www.linkedin.com/jobs/view/4496666662
"""
    jobs = _extract_jobs(sample, "2026-12-08T10:00:00+00:00")

    assert len(jobs) == 1
    assert jobs[0]["title"] == "Data Analyst"
    assert jobs[0]["company"] == "Google"

