from unittest import TestCase
from unittest.mock import patch

from pages.views import (
    _cached_public_demo_fetch,
    _normalize_public_session_jobs,
    _public_job_matches_filters,
    _store_live_fetch_results,
)


class PublicSessionSearchTests(TestCase):
    def sample_jobs(self):
        return [
            {
                "source": "Public Feed", "source_id": "analyst-1", "title": "Product Data Analyst",
                "company": "Example Co", "location": "Bengaluru, India", "work_mode": "Hybrid",
                "employment_type": "Full-time", "experience": "1–3 years", "skills": ["SQL", "Python"],
                "description": "Analyze product metrics.", "url": "https://jobs.example/analyst",
            },
            {
                "source": "Public Feed", "source_id": "remote-1", "title": "Data Quality Analyst",
                "company": "Remote Co", "location": "Remote, India", "work_mode": "Remote",
                "employment_type": "Full-time", "skills": "SQL, Excel", "description": "Data checks.",
                "url": "https://jobs.example/remote",
            },
            {
                "source": "Public Feed", "source_id": "hybrid-elsewhere", "title": "Analyst",
                "company": "Outside Co", "location": "Mumbai, India", "work_mode": "Hybrid",
                "employment_type": "Full-time", "url": "https://jobs.example/outside",
            },
            {
                "source": "Public Feed", "source_id": "remote-unclear", "title": "Remote Analyst",
                "company": "Unclear Co", "location": "Remote, APAC", "work_mode": "Remote",
                "employment_type": "Full-time", "url": "https://jobs.example/unclear",
            },
        ]

    def test_normalizes_only_eligible_session_results_and_keeps_dates_truthful(self):
        jobs = self.sample_jobs()
        jobs.append(jobs[0].copy())
        normalized = _normalize_public_session_jobs(jobs)
        self.assertEqual([job["source_id"] for job in normalized], ["analyst-1", "remote-1"])
        self.assertEqual(normalized[0]["posted_at"], "")
        self.assertTrue(normalized[0]["last_seen_at"])
        self.assertEqual(normalized[1]["skills"], ["SQL", "Excel"])
        self.assertLess(normalized[0]["id"], 0)

    def test_filters_live_jobs_by_query_location_mode_and_employment(self):
        jobs = _normalize_public_session_jobs(self.sample_jobs())
        filters = {"query": "product data", "location": "Bengaluru", "work_mode": "Hybrid", "employment_type": "Full-time"}
        self.assertTrue(_public_job_matches_filters(jobs[0], filters))
        self.assertFalse(_public_job_matches_filters(jobs[1], filters))
        self.assertFalse(_public_job_matches_filters(jobs[0], {**filters, "work_mode": "Remote"}))

    def test_public_fetch_results_stay_in_session_without_database_import(self):
        state = {}
        with patch("pages.views.import_live_jobs") as importer:
            _store_live_fetch_results(self.sample_jobs(), ("analyst", "bangalore"), public_demo=True, session_state=state)
        importer.assert_not_called()
        self.assertEqual(len(state["public_live_jobs"]), 2)
        self.assertEqual(state["public_live_signature"], ("analyst", "bangalore"))

    def test_cached_fetch_reuses_approved_feed_responses(self):
        _cached_public_demo_fetch.clear()
        company = {"jobs_by_source": {"Employer board": self.sample_jobs()[:1]}, "errors": {}}
        public = {"Youth4work": [], "Jobicy": [], "Remote OK": [], "Himalayas": [], "YubHub": [], "errors": {}}
        with patch("pages.views.company_boards.fetch_company_jobs_detailed", return_value=company) as company_fetch, \
             patch("pages.views.fetch_public_jobs", return_value=public) as public_fetch:
            first = _cached_public_demo_fetch("profile roles", "Bangalore")
            second = _cached_public_demo_fetch("profile roles", "Bangalore")
        self.assertEqual(first, second)
        company_fetch.assert_called_once_with()
        public_fetch.assert_called_once_with("profile roles", "Bangalore")
        _cached_public_demo_fetch.clear()


if __name__ == "__main__":
    import unittest
    unittest.main()
