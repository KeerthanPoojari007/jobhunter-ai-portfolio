import unittest
from datetime import datetime, timedelta, timezone

from pages.views import _experience_summary, _markdown_bullets, _match_component_values, _outside_posting_window, _page_items, _posting_freshness_label, _profile_role_queries


class ProfileQueryCoverageTests(unittest.TestCase):
    def test_posting_freshness_warns_for_verified_older_posts(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        label = _posting_freshness_label(
            {"posted_at": "2026-11-20T12:00:00Z"}, now=now
        )
        self.assertIn("Posted 14 days ago", label)
        self.assertIn("confirm still open", label)

    def test_posting_freshness_does_not_warn_for_recent_posts_or_demo_records(self):
        now = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
        recent = _posting_freshness_label(
            {"posted_at": "2026-12-03T12:00:00Z"}, now=now
        )
        demo = _posting_freshness_label(
            {"is_demo": 1, "posted_at": "2026-10-01"}, now=now
        )
        self.assertEqual(recent, "Posted 1 day ago")
        self.assertEqual(demo, "")

    def test_missing_posting_date_is_explicit_about_source_update_or_status(self):
        updated = _posting_freshness_label({"last_updated_at": "2026-12-01T08:00:00Z"})
        unknown = _posting_freshness_label({})
        self.assertIn("source updated 2026-12-01", updated)
        self.assertIn("confirm still open", updated)
        self.assertIn("check source for current status", unknown)

    def test_missing_experience_requirements_prompt_source_verification(self):
        self.assertIn("check source listing", _experience_summary(""))
        self.assertIn("check source requirements", _experience_summary("Senior"))

    def test_match_components_are_ready_for_direct_card_display(self):
        self.assertEqual(
            _match_component_values({"skills": 75, "role": 60, "location": 100}),
            [
                ("Skills", "75%", True),
                ("Role relevance", "60%", True),
                ("Experience", "—", False),
                ("Location", "100%", True),
            ],
        )

    def test_description_bullets_use_real_line_breaks_and_escape_markup(self):
        self.assertEqual(
            _markdown_bullets(["First requirement", "Use <script>alert(1)</script>"]),
            "- First requirement\n- Use &lt;script&gt;alert(1)&lt;/script&gt;",
        )

    def test_collects_all_profile_and_explicit_resume_roles_without_duplicates(self):
        profile = {"target_roles": ["Data Analyst", "Business Analyst", "Data Analyst"]}
        resume = {"target_job_roles": ["LLM Evaluator", "Business Analyst"]}

        self.assertEqual(
            _profile_role_queries(profile, resume),
            [
                "Data Analyst", "Business Analyst", "LLM Evaluator",
                "Business Intelligence Analyst", "Product Analyst", "Reporting Analyst", "AI Data Trainer",
            ],
        )

    def test_result_paging_bounds_cards_and_clamps_stale_page(self):
        items = [{"id": index} for index in range(47)]

        page, number, count = _page_items(items, 1)
        self.assertEqual((len(page), number, count), (20, 1, 3))
        page, number, count = _page_items(items, 3)
        self.assertEqual((len(page), number, count), (7, 3, 3))
        self.assertEqual(page[0]["id"], 40)
        self.assertEqual(_page_items(items, 99)[1:], (3, 3))
        self.assertEqual(_page_items(items, 0)[1:], (1, 3))
        self.assertEqual(_page_items([], 3), ([], 1, 1))

    def test_broader_posting_window_includes_undated_and_older_live_listings_only(self):
        old_date = (datetime.now(timezone.utc) - timedelta(days=12)).isoformat()
        recent_date = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        jobs = [
            {"id": "old", "posted_at": old_date},
            {"id": "unknown", "posted_at": ""},
            {"id": "recent", "posted_at": recent_date},
            {"id": "demo", "posted_at": "", "is_demo": 1},
        ]
        self.assertEqual(
            [job["id"] for job in _outside_posting_window(jobs, 7)],
            ["old", "unknown"],
        )

    def test_uses_relevant_fallback_roles_only_when_profile_has_none(self):
        self.assertEqual(
            _profile_role_queries({}),
            [
                "Data Analyst", "Business Analyst", "Data QA", "Quality Analyst",
                "Research Analyst", "Operations Analyst", "LLM Evaluator",
                "Data Annotation", "AI Data Curation", "Business Intelligence Analyst",
                "Product Analyst", "Reporting Analyst", "Data Quality Analyst", "AI Data Trainer",
            ],
        )

    def test_adds_data_quality_search_from_profile_skills_without_duplicates(self):
        roles = _profile_role_queries(
            {"target_roles": ["Data QA Analyst"], "skills": ["Data Validation"]}
        )
        self.assertEqual(roles.count("Data Quality Analyst"), 1)


if __name__ == "__main__":
    unittest.main()
