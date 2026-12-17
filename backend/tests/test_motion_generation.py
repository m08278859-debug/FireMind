import unittest

from motion_generation import motion_configuration_status, blocked_motion_prompt_reason


class RetiredPaidMotionAdapterTests(unittest.TestCase):
    def test_paid_motion_models_are_retired(self):
        status = motion_configuration_status()
        self.assertFalse(status["kimodo"]["configured"])
        self.assertFalse(status["uthana"]["configured"])
        self.assertTrue(status["kimodo"]["retired"])
        self.assertTrue(status["uthana"]["retired"])

    def test_no_paid_provider_gate_remains(self):
        status = motion_configuration_status()
        self.assertFalse(status["kimodo"]["paid"])
        self.assertFalse(status["uthana"]["paid"])

    def test_legacy_motion_filter_does_not_replace_shared_policy(self):
        self.assertIsNone(blocked_motion_prompt_reason("A person smiles and waves."))


if __name__ == "__main__":
    unittest.main()
