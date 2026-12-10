
import unittest

from matching.scoring import score_job, rank_jobs
from matching.sorting import sort_jobs


class MatchingEngineTests(unittest.TestCase):

    def setUp(self):
        self.profile = {
            "skills": ["Python", "SQL", "Excel", "Power BI"],
            "target_roles": ["Data Analyst", "Business Analyst"],
            "experience_level": "0-2 years",
            "locations": ["Bengaluru"],
        }

        self.job = {
            "title": "Junior Data Analyst",
            "company": "Example Company",
            "location": "Bengaluru",
            "work_mode": "Hybrid",
            "experience": "0-2 years",
            "skills": ["Python", "SQL", "Excel"],
            "created_at": "2026-12-01",
        }

    def test_score_is_between_zero_and_100(self):
        score = score_job(self.job, self.profile)
        self.assertGreaterEqual(score, 0)
        self.assertLessEqual(score, 100)

    def test_matching_skills_are_recognised(self):
        ranked = rank_jobs([self.job], self.profile)
        self.assertEqual(
            set(ranked[0]["matching_skills"]),
            {"python", "sql", "excel"},
        )

    def test_missing_skills_are_reported(self):
        job = {**self.job, "skills": ["Python", "SQL", "Tableau"]}
        ranked = rank_jobs([job], self.profile)
        self.assertEqual(ranked[0]["missing_skills"], ["tableau"])

    def test_skill_aliases_are_supported(self):
        job = {**self.job, "skills": ["PowerBI"]}
        ranked = rank_jobs([job], self.profile)
        self.assertIn("power bi", ranked[0]["matching_skills"])

    def test_score_breakdown_is_returned(self):
        ranked = rank_jobs([self.job], self.profile)
        breakdown = ranked[0]["score_breakdown"]
        self.assertIn("skills", breakdown)
        self.assertIn("role", breakdown)
        self.assertIn("experience", breakdown)
        self.assertIn("location", breakdown)

    def test_realistic_ideal_and_adjacent_analytics_roles_have_distinct_scores(self):
        profile = {
            "skills": ["SQL", "Excel", "Python", "Power BI"],
            "target_roles": ["Data Analyst", "Business Analyst"],
            "experience_level": "0-2 years",
            "locations": ["Bengaluru"],
        }
        ideal = {
            "title": "Data Analyst", "location": "Bengaluru, India",
            "experience": "0-2 years", "skills": ["SQL", "Excel", "Python", "Power BI"],
        }
        adjacent = {
            "title": "Business Intelligence Analyst", "location": "Bengaluru, India",
            "experience": "1-3 years", "skills": ["SQL", "Excel", "Power BI", "Looker"],
        }
        ideal_result, adjacent_result = rank_jobs([ideal, adjacent], profile)
        self.assertEqual(ideal_result["title"], "Data Analyst")
        self.assertEqual(ideal_result["match_score"], 100)
        self.assertGreater(adjacent_result["score_breakdown"]["role"], 0)
        self.assertLess(adjacent_result["match_score"], ideal_result["match_score"])
        self.assertIn("looker", adjacent_result["missing_skills"])

    def test_large_experience_gap_is_penalized_and_eligible_role_ranks_first(self):
        profile = {**self.profile, "experience_level": "1–3 years"}
        suitable = {**self.job, "title": "Data Analyst", "experience": "1-3 years"}
        over_levelled = {**self.job, "title": "Data Analyst", "experience": "5-6 years"}
        ranked = rank_jobs([over_levelled, suitable], profile)
        self.assertEqual(ranked[0]["experience"], "1-3 years")
        self.assertEqual(ranked[0]["experience_fit"], True)
        self.assertEqual(ranked[1]["experience_fit"], False)
        self.assertEqual(ranked[1]["score_breakdown"]["experience"], 20)
        self.assertIn("experience minimum is above", ranked[1]["match_explanation"])

    def test_mojibake_dash_in_saved_profile_still_parses_as_experience_range(self):
        # This exact text is present in the existing local profile database.
        profile = {**self.profile, "experience_level": "1â€“3 years"}
        job = {**self.job, "experience": "5-10 years"}
        result = rank_jobs([job], profile)[0]
        self.assertFalse(result["experience_fit"])
        self.assertEqual(result["score_breakdown"]["experience"], 20)

    def test_unrelated_company_history_does_not_override_job_experience_requirement(self):
        job = {
            **self.job,
            "experience": "Senior",
            "description": (
                "During 15 years of implementation work. Qualifications: "
                "5-10 years of experience at a research firm."
            ),
        }
        result = rank_jobs([job], {**self.profile, "experience_level": "1â€“3 years"})[0]
        self.assertFalse(result["experience_fit"])
        self.assertEqual(result["score_breakdown"]["experience"], 20)

    def test_experience_requirement_can_be_read_from_description_without_guessing(self):
        job = {**self.job, "experience": "", "description": "Requirements: 5–6 years of relevant experience."}
        ranked = rank_jobs([job], {**self.profile, "experience_level": "1–3 years"})[0]
        self.assertFalse(ranked["experience_fit"])
        self.assertEqual(ranked["score_breakdown"]["experience"], 20)

    def test_explicit_minimum_year_cue_is_preserved_for_eligibility_filter(self):
        profile = {**self.profile, "experience_level": "1–3 years"}
        for wording in ("Minimum of 4 years of experience.", "At least 5 years of experience."):
            with self.subTest(wording=wording):
                job = {**self.job, "experience": "Senior level", "description": wording}
                result = rank_jobs([job], profile)[0]
                self.assertFalse(result["experience_fit"])
                self.assertIn("experience minimum is above", result["match_explanation"])

    def test_description_years_override_a_non_numeric_level_label(self):
        job = {
            **self.job,
            "experience": "Senior level",
            "description": "Minimum of 5–6 years of relevant experience required.",
        }
        result = rank_jobs([job], {**self.profile, "experience_level": "1–3 years"})[0]
        self.assertFalse(result["experience_fit"])
        self.assertEqual(result["score_breakdown"]["experience"], 20)

    def test_unknown_experience_requirement_stays_unclassified(self):
        job = {**self.job, "experience": "", "description": "Build dashboards and work with analysts."}
        ranked = rank_jobs([job], {**self.profile, "experience_level": "1–3 years"})[0]
        self.assertIsNone(ranked["experience_fit"])
        self.assertNotIn("experience", ranked["score_breakdown"])

    def test_unrelated_role_in_different_city_is_not_a_close_background_fit(self):
        job = {
            "title": "Warehouse Operations Manager", "location": "Hyderabad, India",
            "work_mode": "On-site", "experience": "8+ years", "skills": ["Inventory Control", "Logistics"],
        }
        result = rank_jobs([job], self.profile)[0]
        self.assertLess(result["score_breakdown"]["role"], 25)
        self.assertEqual(result["score_breakdown"]["location"], 0)
        self.assertFalse(result["background_fit"])

    def test_seniority_prefix_does_not_reduce_an_exact_target_title(self):
        job = {**self.job, "title": "Senior Data Analyst"}
        ranked = rank_jobs([job], {"target_roles": ["Data Analyst"]})
        self.assertEqual(ranked[0]["score_breakdown"]["role"], 100)

    def test_unrelated_shared_title_terms_do_not_create_a_perfect_role_match(self):
        job = {**self.job, "title": "Business Strategy Expert Evaluator"}
        profile = {"target_roles": ["Business Analyst", "Data Analyst"]}
        ranked = rank_jobs([job], profile)
        self.assertLess(ranked[0]["score_breakdown"]["role"], 50)

    def test_match_explanation_is_returned(self):
        ranked = rank_jobs([self.job], self.profile)
        self.assertTrue(ranked[0]["match_explanation"])

    def test_jobs_are_ranked_by_match_score(self):
        weaker_job = {
            **self.job,
            "title": "Unrelated Assistant",
            "skills": ["Tableau"],
        }

        ranked = rank_jobs([weaker_job, self.job], self.profile)

        self.assertGreaterEqual(
            ranked[0]["match_score"],
            ranked[1]["match_score"],
        )
        self.assertEqual(ranked[0]["title"], "Junior Data Analyst")

    def test_sorting_verified_dates_keeps_unknown_dates_last(self):
        jobs = [
            {"title": "unknown", "posted_at": ""},
            {"title": "older", "posted_at": "2026-11-01"},
            {"title": "newer", "posted_at": "2026-12-03T12:00:00Z"},
        ]
        self.assertEqual([job["title"] for job in sort_jobs(jobs, "Newest verified posting")], ["newer", "older", "unknown"])

    def test_sorting_feed_observations_does_not_use_posting_date(self):
        jobs = [
            {"title": "recent posting", "posted_at": "2026-12-04", "last_seen_at": "2026-12-01T00:00:00Z"},
            {"title": "old posting", "posted_at": "2025-01-01", "last_seen_at": "2026-12-03T00:00:00Z"},
        ]
        self.assertEqual([job["title"] for job in sort_jobs(jobs, "Recently seen in feed")], ["old posting", "recent posting"])

    def test_unknown_information_is_not_penalised(self):
        job = {
            "title": "Data Analyst",
            "skills": ["Python"],
        }
        profile = {"skills": ["Python"]}
        ranked = rank_jobs([job], profile)
        self.assertEqual(ranked[0]["score_breakdown"], {"skills": 100})
        self.assertEqual(ranked[0]["match_score"], 100)
        self.assertEqual(ranked[0]["match_information_status"], "available")



    def test_listing_without_recognized_requirements_has_insufficient_status(self):
        job = {
            "title": "Data Analyst",
            "description": "",
            "skills": [],
            "experience": "",
        }
        profile = {
            "target_roles": ["Data Analyst"],
            "location": "Bengaluru",
        }
        ranked = rank_jobs([job], profile)
        self.assertEqual(ranked[0]["match_information_status"], "insufficient")
if __name__ == "__main__":
    unittest.main()
