import unittest
from unittest.mock import patch

from sources import public_boards


class PublicFeedLocationTests(unittest.TestCase):

    def setUp(self):
        public_boards._JOBICY_CACHE.clear()
        public_boards._REMOTEOK_CACHE.clear()
        public_boards._HIMALAYAS_CACHE.clear()

    def test_jobicy_keeps_india_and_rejects_broad_regions(self):
        payload = {
            "jobs": [
                {
                    "id": "india-1",
                    "jobTitle": "Data Analyst",
                    "companyName": "India Company",
                    "jobGeo": "India",
                    "url": "https://example.com/india-job",
                },
                {
                    "id": "apac-1",
                    "jobTitle": "Data Analyst",
                    "companyName": "APAC Company",
                    "jobGeo": "APAC",
                    "url": "https://example.com/apac-job",
                },
                {
                    "id": "world-1",
                    "jobTitle": "Data Analyst",
                    "companyName": "Global Company",
                    "jobGeo": "Worldwide",
                    "url": "https://example.com/world-job",
                },
            ]
        }

        with patch.object(public_boards, "_request_json", return_value=payload):
            jobs = public_boards.fetch_jobicy_jobs("data analyst")

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source_id"], "india-1")
        self.assertEqual(jobs[0]["source"], "Jobicy (public remote feed)")
        self.assertEqual(jobs[0]["url"], "https://example.com/india-job")

    def test_himalayas_requires_explicit_india_restriction_and_keeps_source_link(self):
        eligible = {
            "guid": "example/data-analyst", "title": "Data Analyst",
            "companyName": "Example Co", "locationRestrictions": ["India"],
            "applicationLink": "https://himalayas.app/jobs/example/data-analyst",
            "pubDate": 1764806400, "categories": ["Analytics"],
            "employmentType": "Full Time", "seniority": ["Entry-level"],
        }
        payloads = [
            {"totalCount": 3, "jobs": [eligible,
                {**eligible, "guid": "worldwide/role", "locationRestrictions": []},
                {**eligible, "guid": "apac/role", "locationRestrictions": ["Asia"]}]},
            {"totalCount": 3, "jobs": []},
        ]
        with patch.object(public_boards, "_request_json", side_effect=payloads) as request:
            jobs, errors = public_boards._fetch_himalayas_jobs_detailed("data analyst")

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source"], "Himalayas (public remote API)")
        self.assertEqual(jobs[0]["url"], eligible["applicationLink"])
        self.assertEqual(jobs[0]["posted_at"], "")
        self.assertTrue(jobs[0]["last_updated_at"])
        self.assertIn("country=IN", request.call_args_list[0].args[0])
        self.assertIn("exclude_worldwide=true", request.call_args_list[0].args[0])
        self.assertEqual(errors, [])

    def test_remoteok_keeps_india_and_rejects_broad_regions(self):
        payload = [
            {
                "id": "india-1",
                "position": "Data Analyst",
                "company": "India Company",
                "location": "India",
                "url": "https://example.com/india-job",
            },
            {
                "id": "apac-1",
                "position": "Data Analyst",
                "company": "APAC Company",
                "location": "APAC",
                "url": "https://example.com/apac-job",
            },
            {
                "id": "world-1",
                "position": "Data Analyst",
                "company": "Global Company",
                "location": "Worldwide",
                "url": "https://example.com/world-job",
            },
        ]

        with patch.object(public_boards, "_request_json", return_value=payload):
            jobs = public_boards.fetch_remoteok_jobs("data analyst")

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source_id"], "india-1")
        self.assertEqual(jobs[0]["source"], "Remote OK (public remote feed)")
        self.assertEqual(jobs[0]["url"], "https://example.com/india-job")


if __name__ == "__main__":
    unittest.main()
