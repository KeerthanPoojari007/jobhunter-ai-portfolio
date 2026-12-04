import unittest

from sources.location_rules import india_bengaluru_eligible


class LocationEligibilityTests(unittest.TestCase):

    def test_india_remote_is_accepted(self):
        self.assertTrue(india_bengaluru_eligible({
            "location": "Remote - India",
            "work_mode": "Remote",
        }))

    def test_bengaluru_remote_is_accepted(self):
        self.assertTrue(india_bengaluru_eligible({
            "location": "Remote - Bengaluru",
            "work_mode": "Remote",
        }))

    def test_apac_only_remote_is_rejected(self):
        self.assertFalse(india_bengaluru_eligible({
            "location": "Remote - APAC",
            "work_mode": "Remote",
        }))

    def test_worldwide_only_remote_is_rejected(self):
        self.assertFalse(india_bengaluru_eligible({
            "location": "Worldwide",
            "work_mode": "Remote",
        }))

    def test_bengaluru_hybrid_is_accepted(self):
        self.assertTrue(india_bengaluru_eligible({
            "location": "Bengaluru, India",
            "work_mode": "Hybrid",
        }))

    def test_hyderabad_onsite_is_rejected(self):
        self.assertFalse(india_bengaluru_eligible({
            "location": "Hyderabad, India",
            "work_mode": "Onsite",
        }))

    def test_bengaluru_onsite_is_accepted(self):
        self.assertTrue(india_bengaluru_eligible({
            "location": "Bengaluru, India",
            "work_mode": "Onsite",
        }))


if __name__ == "__main__":
    unittest.main()
