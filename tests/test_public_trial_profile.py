from unittest import TestCase

from pages.views import _public_trial_values


class PublicTrialProfileTests(TestCase):
    def test_splits_roles_and_skills_and_removes_duplicates(self):
        profile = _public_trial_values(
            "Data Analyst, Business Analyst; data analyst",
            "Python, SQL; Excel\npython",
            "Entry level",
        )
        self.assertEqual(profile["target_roles"], ["Data Analyst", "Business Analyst"])
        self.assertEqual(profile["skills"], ["Python", "SQL", "Excel"])

    def test_limits_roles_skills_and_item_length(self):
        roles = ", ".join(f"Role {i}" for i in range(8))
        skills = ", ".join(f"Skill {i}" for i in range(35))
        profile = _public_trial_values(roles, skills, "")
        self.assertEqual(len(profile["target_roles"]), 5)
        self.assertEqual(len(profile["skills"]), 30)

        long_profile = _public_trial_values("A" * 100, "B" * 100, "")
        self.assertEqual(len(long_profile["target_roles"][0]), 80)
        self.assertEqual(len(long_profile["skills"][0]), 80)

    def test_normalizes_whitespace_and_ignores_empty_values(self):
        profile = _public_trial_values(
            "  Data   Analyst  , , Business Analyst ",
            " Python  ,   SQL ",
            "",
        )
        self.assertEqual(profile["target_roles"], ["Data Analyst", "Business Analyst"])
        self.assertEqual(profile["skills"], ["Python", "SQL"])

    def test_accepts_only_supported_experience_ranges(self):
        valid = ["", "Entry level", "1\u20133 years", "3\u20135 years", "5\u20138 years", "8+ years"]
        for experience in valid:
            with self.subTest(experience=experience):
                self.assertEqual(
                    _public_trial_values("", "", experience)["experience_level"],
                    experience,
                )

        self.assertEqual(
            _public_trial_values("", "", "20 years")["experience_level"],
            "",
        )

    def test_profile_has_fixed_location_and_no_resume_content(self):
        profile = _public_trial_values("Data Analyst", "Python", "Entry level")
        self.assertEqual(profile["locations"], ["Bengaluru"])
        self.assertEqual(profile["resume_text"], "")


if __name__ == "__main__":
    import unittest
    unittest.main()
