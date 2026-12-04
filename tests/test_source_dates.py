import unittest
from unittest.mock import patch

from sources import public_boards


class SourceDateTests(unittest.TestCase):
    def test_date_only_values_are_validated(self):
        self.assertEqual(public_boards._posted_iso("2026-12-04"), "2026-12-04")
        self.assertEqual(public_boards._posted_iso("2026-02-30"), "")
        self.assertEqual(public_boards._posted_iso("not-a-date"), "")

    def test_offset_timestamp_is_normalized_to_utc(self):
        value = public_boards._posted_iso("2026-12-04T12:00:00+05:30")
        self.assertEqual(value, "2026-12-04T06:30:00+00:00")

    def test_yubhub_partial_detail_failure_is_counted_and_successes_remain(self):
        public_boards._YUBHUB_CACHE.clear()
        search_payload = {"data": {"jobs": [
            {"id": "bad", "title": "Data Analyst", "company": "Example"},
            {"id": "good", "title": "Business Analyst", "company": "Example"},
        ]}}
        detail_payload = {"data": {
            "id": "good", "title": "Business Analyst", "company": "Example",
            "location": "Bengaluru, India", "posted_at": 1796385600000,
            "work_arrangement": "hybrid", "source_url": "https://example.com/job",
        }}

        def request(url, **kwargs):
            if url.startswith(public_boards.YUBHUB_URL):
                return search_payload
            if url.endswith("/bad"):
                raise TimeoutError("upstream timed out")
            return detail_payload

        with patch.object(public_boards, "_request_json", side_effect=request):
            jobs, errors = public_boards._fetch_yubhub_jobs_detailed("analyst", "Bengaluru")

        self.assertEqual([job["source_id"] for job in jobs], ["good"])
        self.assertEqual(errors, ["TimeoutError"])

    def test_public_fetch_queries_each_profile_role_and_deduplicates_results(self):
        youth_first = {"source": "Youth4work", "source_id": "y1", "title": "Data Analyst"}
        youth_second = {"source": "Youth4work", "source_id": "y2", "title": "Business Analyst"}
        jobicy_first = {"source": "Jobicy", "source_id": "j1", "title": "Data Analyst"}
        jobicy_second = {"source": "Jobicy", "source_id": "j2", "title": "Business Analyst"}
        with (
            patch.object(public_boards, "fetch_youth4work_jobs", side_effect=[[youth_first], [youth_first, youth_second]]) as youth,
            patch.object(public_boards, "fetch_jobicy_jobs", side_effect=[[jobicy_first], [jobicy_first, jobicy_second]]) as jobicy,
            patch.object(public_boards, "fetch_remoteok_jobs", return_value=[]),
            patch.object(public_boards, "_fetch_himalayas_jobs_detailed", side_effect=[([{"source": "Himalayas", "source_id": "h1"}], []), ([{"source": "Himalayas", "source_id": "h2"}], [])]) as himalayas,
            patch.object(public_boards, "_fetch_yubhub_jobs_detailed", return_value=([], [])),
        ):
            result = public_boards.fetch_public_jobs(
                '"Data Analyst" OR "Business Analyst"', "Bengaluru"
            )

        expected_terms = ["Data Analyst", "Business Analyst"]
        self.assertEqual([call.args[0] for call in youth.call_args_list], expected_terms)
        self.assertEqual([call.args[0] for call in jobicy.call_args_list], expected_terms)
        self.assertEqual([call.args[0] for call in himalayas.call_args_list], expected_terms)
        self.assertEqual([job["source_id"] for job in result["Himalayas"]], ["h1", "h2"])
        self.assertEqual([job["source_id"] for job in result["Youth4work"]], ["y1", "y2"])
        self.assertEqual([job["source_id"] for job in result["Jobicy"]], ["j1", "j2"])

    def test_public_fetch_reports_partial_yubhub_failures(self):
        with (
            patch.object(public_boards, "fetch_youth4work_jobs", return_value=[]),
            patch.object(public_boards, "fetch_jobicy_jobs", return_value=[]),
            patch.object(public_boards, "fetch_remoteok_jobs", return_value=[]),
            patch.object(public_boards, "_fetch_himalayas_jobs_detailed", return_value=([], [])),
            patch.object(public_boards, "_fetch_yubhub_jobs_detailed", return_value=([{"title": "Role"}], ["TimeoutError", "TimeoutError"])),
        ):
            result = public_boards.fetch_public_jobs("analyst", "Bengaluru")

        self.assertEqual(len(result["YubHub"]), 1)
        self.assertIn("2 listing detail request(s) failed (2 TimeoutError)", result["errors"]["YubHub"])
        self.assertIn("1 listing(s) were still received", result["errors"]["YubHub"])


if __name__ == "__main__":
    unittest.main()
