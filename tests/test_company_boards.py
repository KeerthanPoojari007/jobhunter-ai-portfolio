import unittest
from unittest.mock import patch

from sources import company_boards


class CompanyBoardTests(unittest.TestCase):

    def test_one_board_failure_does_not_stop_other_boards(self):
        with patch.object(company_boards, "_fetch_fam", side_effect=RuntimeError("Fam unavailable")), \
             patch.object(company_boards, "_fetch_arcana", return_value=[{"title": "Arcana job"}]), \
             patch.object(company_boards, "_fetch_sarvam", return_value=[{"title": "Sarvam job"}]), \
             patch.object(company_boards, "_fetch_grab", return_value=([{"title": "Grab job"}], [])), \
             patch.object(company_boards.workday, "fetch_workday_jobs_detailed", return_value={"jobs_by_source": {"Workday (PwC)": []}, "errors": {}}):

            result = company_boards.fetch_company_jobs_detailed()

        self.assertIn("Fam", result["errors"])
        self.assertEqual(len(result["jobs_by_source"]["Arcana Analytics"]), 1)
        self.assertEqual(len(result["jobs_by_source"]["Sarvam AI"]), 1)
        self.assertEqual(len(result["jobs_by_source"]["Grab"]), 1)

    def test_grab_detail_failure_does_not_stop_other_listings(self):
        listing_data = {
            "content": [
                {
                    "id": "bad",
                    "name": "Data Analyst",
                    "location": {"city": "Bengaluru"},
                    "ref": "bad-detail",
                },
                {
                    "id": "good",
                    "name": "Business Analyst",
                    "location": {"city": "Bengaluru"},
                    "ref": "good-detail",
                },
            ],
            "totalFound": 2,
        }

        valid_details = {
            "id": "good",
            "active": True,
            "name": "Business Analyst",
            "location": {"city": "Bengaluru"},
            "typeOfEmployment": {"label": "Full-time"},
            "jobAd": {"sections": {}},
            "applyUrl": "https://example.com/apply",
        }

        def fake_fetch_json(url):
            if "offset=0" in url:
                return listing_data
            if url == "bad-detail":
                raise RuntimeError("Detail unavailable")
            if url == "good-detail":
                return valid_details
            return {"content": [], "totalFound": 2}

        with patch.object(company_boards, "fetch_json", side_effect=fake_fetch_json):
            jobs, errors = company_boards._fetch_grab()

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["source_id"], "good")
        self.assertEqual(len(errors), 1)
        self.assertIn("Detail unavailable", errors[0])

    def test_backward_compatible_function_returns_flat_list(self):
        detailed = {
            "jobs_by_source": {
                "Fam": [{"title": "Fam job"}],
                "Arcana Analytics": [{"title": "Arcana job"}],
                "Sarvam AI": [],
                "Grab": [{"title": "Grab job"}],
            },
            "errors": {},
        }

        with patch.object(
            company_boards,
            "fetch_company_jobs_detailed",
            return_value=detailed,
        ):
            jobs = company_boards.fetch_company_jobs()

        self.assertEqual(len(jobs), 3)
        self.assertEqual(
            [job["title"] for job in jobs],
            ["Fam job", "Arcana job", "Grab job"],
        )


if __name__ == "__main__":
    unittest.main()
