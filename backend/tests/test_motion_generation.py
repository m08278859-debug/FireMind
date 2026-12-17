import os
import unittest
from unittest.mock import patch

from motion_generation import (
    DEFAULT_KIMODO_VERSION,
    _collect_file_urls,
    _safe_api_url,
    split_motion_segments,
    blocked_motion_prompt_reason,
    motion_configuration_status,
)


class MotionGenerationTests(unittest.TestCase):
    def test_provider_is_disabled_without_server_token(self):
        with patch.dict(os.environ, {"REPLICATE_API_TOKEN": ""}, clear=False):
            status = motion_configuration_status()
            self.assertFalse(status["kimodo"]["configured"])
            self.assertFalse(status["uthana"]["configured"])

    def test_provider_is_configured_with_server_token(self):
        with patch.dict(os.environ, {"REPLICATE_API_TOKEN": "server-only-test-token"}, clear=False):
            status = motion_configuration_status()
            self.assertTrue(status["kimodo"]["configured"])
            self.assertEqual(status["kimodo"]["version"], DEFAULT_KIMODO_VERSION)
            self.assertFalse(status["uthana"]["configured"])

    def test_uthana_is_disabled_by_default_even_with_provider_token(self):
        with patch.dict(
            os.environ,
            {"REPLICATE_API_TOKEN": "server-only-test-token", "FIREMOTION_UTHANA_ENABLED": "0"},
            clear=False,
        ):
            self.assertFalse(motion_configuration_status()["uthana"]["configured"])

    def test_uthana_requires_explicit_server_operator_enablement(self):
        with patch.dict(
            os.environ,
            {"REPLICATE_API_TOKEN": "server-only-test-token", "FIREMOTION_UTHANA_ENABLED": "1"},
            clear=False,
        ):
            self.assertTrue(motion_configuration_status()["uthana"]["configured"])

    def test_neutral_motion_prompt_is_allowed(self):
        self.assertIsNone(blocked_motion_prompt_reason("A person walks slowly and waves hello."))

    def test_non_neutral_action_prompt_is_blocked(self):
        self.assertIsNotNone(blocked_motion_prompt_reason("A character performs a combat movement."))

    def test_kimodo_sequential_prompt_segments_are_parsed(self):
        self.assertEqual(
            split_motion_segments("A person walks. A person turns and waves."),
            ["A person walks.", "A person turns and waves."],
        )

    def test_kimodo_rejects_too_many_motion_segments(self):
        with self.assertRaises(ValueError):
            split_motion_segments(". ".join(["A person walks"] * 11) + ".")

    def test_prediction_poll_url_must_be_replicate_api(self):
        self.assertTrue(_safe_api_url("https://api.replicate.com/v1/predictions/abc"))
        self.assertFalse(_safe_api_url("http://api.replicate.com/v1/predictions/abc"))
        self.assertFalse(_safe_api_url("https://example.com/v1/predictions/abc"))

    def test_output_url_collection_walks_nested_payloads(self):
        urls = _collect_file_urls({
            "result": [{"url": "https://replicate.delivery/file.glb"}],
            "metadata": {"preview": "https://replicate.delivery/preview.mp4"},
        })
        self.assertEqual(len(urls), 2)
        self.assertIn("https://replicate.delivery/file.glb", urls)


if __name__ == "__main__":
    unittest.main()
