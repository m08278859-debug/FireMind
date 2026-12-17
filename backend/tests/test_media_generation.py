import unittest

from media_generation import (
    blocked_media_prompt_reason,
    generate_image,
    generate_video,
    media_configuration_status,
    MediaProviderNotConfigured,
)


class RetiredPaidMediaProviderTests(unittest.TestCase):
    def test_no_metered_image_or_video_provider_is_configured(self):
        status = media_configuration_status()
        self.assertFalse(status["image"]["configured"])
        self.assertFalse(status["video"]["configured"])
        self.assertFalse(status["image"]["paid"])
        self.assertFalse(status["video"]["paid"])

    def test_unsafe_prompts_are_still_blocked(self):
        self.assertIsNotNone(blocked_media_prompt_reason("Create a graphic gore scene"))
        self.assertIsNotNone(blocked_media_prompt_reason("Make a deepfake video"))
        self.assertIsNotNone(blocked_media_prompt_reason("Create a firearm image"))
        self.assertIsNone(blocked_media_prompt_reason("A peaceful cabin beside a lake"))

    def test_no_external_provider_calls_can_be_made(self):
        with self.assertRaises(MediaProviderNotConfigured):
            generate_image("A peaceful landscape")
        with self.assertRaises(MediaProviderNotConfigured):
            generate_video("A peaceful landscape")


if __name__ == "__main__":
    unittest.main()
