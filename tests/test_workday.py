
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from sources import workday, company_boards


class WorkdayAdapterTests(unittest.TestCase):

    def test_analyst_job_is_normalised_correctly(self):
        item = {
            "title": "Data Analyst",
            "externalPath": "/job/Bengaluru/Data-Analyst_123",
            "locationsText": "Bengaluru",
            "bulletFields": ["123"],
            "timeType": "Full time",
            "postedOn": "Posted 11 Days Ago",
        }

        job = workday._normalise_job(
            item, workday.WORKDAY_BOARDS["PwC"]
        )

        self.assertIsNotNone(job)
        self.assertEqual(job["source_id"], "/job/Bengaluru/Data-Analyst_123")
        self.assertEqual(job["company"], "PwC")
        self.assertEqual(job["location"], "Bengaluru")
        self.assertEqual(job["posted_at"], "")
        self.assertEqual(job["employment_type"], "Full time")
        self.assertTrue(job["url"].endswith("/job/Bengaluru/Data-Analyst_123"))

    def test_irrelevant_title_is_excluded(self):
        item = {
            "title": "Software Engineer",
            "externalPath": "/job/Bengaluru/Software-Engineer_456",
            "locationsText": "Bengaluru",
        }

        job = workday._normalise_job(
            item, workday.WORKDAY_BOARDS["PwC"]
        )

        self.assertIsNone(job)

    def test_invalid_application_path_is_excluded(self):
        item = {
            "title": "Data Analyst",
            "externalPath": "javascript:alert(1)",
            "locationsText": "Bengaluru",
        }

        job = workday._normalise_job(
            item, workday.WORKDAY_BOARDS["PwC"]
        )

        self.assertIsNone(job)

    def test_valid_absolute_workday_url_is_accepted(self):
        item = {
            "title": "Data Analyst",
            "externalPath": (
                "https://pwc.wd3.myworkdayjobs.com/"
                "job/Bengaluru/Data-Analyst_123"
            ),
            "locationsText": "Bengaluru",
        }

        job = workday._normalise_job(
            item, workday.WORKDAY_BOARDS["PwC"]
        )

        self.assertIsNotNone(job)
        self.assertEqual(job["url"], item["externalPath"])

    def test_external_domain_is_rejected(self):
        item = {
            "title": "Data Analyst",
            "externalPath": "https://evil.example/job/123",
            "locationsText": "Bengaluru",
        }

        job = workday._normalise_job(
            item, workday.WORKDAY_BOARDS["PwC"]
        )

        self.assertIsNone(job)

    def test_spoofed_workday_domain_is_rejected(self):
        item = {
            "title": "Data Analyst",
            "externalPath": (
                "https://pwc.wd3.myworkdayjobs.com.evil.example/job/123"
            ),
            "locationsText": "Bengaluru",
        }

        job = workday._normalise_job(
            item, workday.WORKDAY_BOARDS["PwC"]
        )

        self.assertIsNone(job)

    def test_protocol_relative_url_is_rejected(self):
        item = {
            "title": "Data Analyst",
            "externalPath": "//evil.example/job/123",
            "locationsText": "Bengaluru",
        }

        job = workday._normalise_job(
            item, workday.WORKDAY_BOARDS["PwC"]
        )

        self.assertIsNone(job)

    def test_http_absolute_url_is_rejected(self):
        item = {
            "title": "Data Analyst",
            "externalPath": "http://pwc.wd3.myworkdayjobs.com/job/123",
            "locationsText": "Bengaluru",
        }

        job = workday._normalise_job(
            item, workday.WORKDAY_BOARDS["PwC"]
        )

        self.assertIsNone(job)

    def test_http_429_is_reported_without_retry(self):
        error = HTTPError(
            workday.WORKDAY_BOARDS["PwC"]["endpoint"],
            429,
            "Too Many Requests",
            {},
            None,
        )

        with patch.object(workday, "urlopen", side_effect=error) as mocked:
            with self.assertRaisesRegex(RuntimeError, "rate limit"):
                workday._fetch_board(workday.WORKDAY_BOARDS["PwC"])

        mocked.assert_called_once()

    def test_workday_failure_does_not_stop_other_sources(self):
        with patch.object(company_boards, "_fetch_fam", return_value=[]), \
             patch.object(company_boards, "_fetch_arcana", return_value=[]), \
             patch.object(company_boards, "_fetch_sarvam", return_value=[]), \
             patch.object(company_boards, "_fetch_grab", return_value=([], [])), \
             patch.object(
                 company_boards.workday,
                 "fetch_workday_jobs_detailed",
                 return_value={
                     "jobs_by_source": {"Workday (PwC)": []},
                     "errors": {"Workday (PwC)": "Rate limit reached"},
                 },
             ):
            result = company_boards.fetch_company_jobs_detailed()

        self.assertIn("Workday (PwC)", result["errors"])
        self.assertIn("Fam", result["jobs_by_source"])
        self.assertIn("Grab", result["jobs_by_source"])


if __name__ == "__main__":
    unittest.main()
