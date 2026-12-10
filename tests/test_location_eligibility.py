import unittest

from sources.location_rules import india_bengaluru_eligible, workday_bengaluru_eligible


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


    def test_workday_bengaluru_only_is_accepted(self):
        self.assertTrue(workday_bengaluru_eligible({
            "location": "Bengaluru, India", "work_mode": "Onsite",
        }))

    def test_workday_bengaluru_hybrid_is_accepted(self):
        self.assertTrue(workday_bengaluru_eligible({
            "location": "Bengaluru, India", "work_mode": "Hybrid",
        }))

    def test_workday_bengaluru_kolkata_multi_location_is_rejected(self):
        self.assertFalse(workday_bengaluru_eligible({
            "location": "Kolkata, India; Bengaluru, India", "work_mode": "Onsite",
        }))

    def test_workday_bengaluru_hyderabad_multi_location_is_rejected(self):
        self.assertFalse(workday_bengaluru_eligible({
            "location": "Bengaluru and Hyderabad", "work_mode": "Hybrid",
        }))

    def test_workday_india_remote_is_accepted(self):
        self.assertTrue(workday_bengaluru_eligible({
            "location": "Remote - India", "work_mode": "Remote",
        }))

    def test_workday_apac_remote_is_rejected(self):
        self.assertFalse(workday_bengaluru_eligible({
            "location": "Remote - APAC", "work_mode": "Remote",
        }))

    def test_workday_worldwide_remote_is_rejected(self):
        self.assertFalse(workday_bengaluru_eligible({
            "location": "Worldwide", "work_mode": "Remote",
        }))

    def test_workday_unspecified_location_is_rejected(self):
        self.assertFalse(workday_bengaluru_eligible({
            "location": "", "work_mode": "Not specified",
        }))


    def test_remote_pune_is_accepted(self):
        self.assertTrue(india_bengaluru_eligible({
            "location": "Remote - Pune",
            "work_mode": "Remote",
        }))

    def test_workday_remote_pune_is_accepted(self):
        self.assertTrue(workday_bengaluru_eligible({
            "location": "Remote - Pune",
            "work_mode": "Remote",
        }))

    def test_workday_remote_mode_with_india_location_is_accepted(self):
        self.assertTrue(workday_bengaluru_eligible({
            "location": "India",
            "work_mode": "Remote",
        }))

    def test_indianapolis_is_not_mistaken_for_india(self):
        job = {
            "location": "Remote - Indianapolis",
            "work_mode": "Remote",
        }
        self.assertFalse(india_bengaluru_eligible(job))
        self.assertFalse(workday_bengaluru_eligible(job))

if __name__ == "__main__":
    unittest.main()
