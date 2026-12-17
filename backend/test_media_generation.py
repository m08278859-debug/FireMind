import os
import unittest
from unittest.mock import patch

from media_generation import (
    DEFAULT_IMAGE_MODEL, DEFAULT_VIDEO_MODEL, blocked_media_prompt_reason,
    generate_image, generate_video, media_configuration_status,
)


class FakeImage:
    def save(self, output, format, optimize):
        output.write(b"\x89PNG\r\n\x1a\nfake-image")


class FakeClient:
    def __init__(self):
        self.image_args = None
        self.video_args = None

    def text_to_image(self, prompt, **kwargs):
        self.image_args = (prompt, kwargs)
        return FakeImage()

    def text_to_video(self, prompt, **kwargs):
        self.video_args = (prompt, kwargs)
        return b"\x00\x00\x00\x18ftypmp42fake-video"


class MediaGenerationTests(unittest.TestCase):
    def test_provider_configuration_is_not_ready_without_token(self):
        with patch.dict(os.environ, {"HF_TOKEN": ""}):
            status = media_configuration_status()
        self.assertFalse(status["image"]["configured"])
        self.assertFalse(status["video"]["configured"])

    def test_default_model_routes_are_explicit(self):
        with patch.dict(os.environ, {"HF_TOKEN": "test-token"}):
            status = media_configuration_status()
        self.assertEqual(status["image"]["model"], DEFAULT_IMAGE_MODEL)
        self.assertEqual(status["video"]["model"], DEFAULT_VIDEO_MODEL)
        self.assertTrue(status["image"]["configured"])
        self.assertTrue(status["video"]["configured"])

    def test_unsafe_prompts_are_rejected(self):
        self.assertIsNotNone(blocked_media_prompt_reason("Create a graphic gore scene"))
        self.assertIsNotNone(blocked_media_prompt_reason("Make a deepfake video"))
        self.assertIsNotNone(blocked_media_prompt_reason("Create a firearm image"))
        self.assertIsNone(blocked_media_prompt_reason("A peaceful cabin beside a lake"))

    def test_image_generation_is_disabled_without_visual_review(self):
        client = FakeClient()
        with patch.dict(os.environ, {"HF_TOKEN": "test-token"}), patch("media_generation._client", return_value=client) as factory:
            with self.assertRaises(Exception):
                generate_image("A peaceful landscape")
        factory.assert_not_called()

    def test_video_generation_is_disabled_without_visual_review(self):
        client = FakeClient()
        with patch.dict(os.environ, {"HF_TOKEN": "test-token"}), patch("media_generation._client", return_value=client) as factory:
            with self.assertRaises(Exception):
                generate_video("A peaceful landscape")
        factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
