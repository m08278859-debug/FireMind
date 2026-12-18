import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import sprongmotion


class SprongMotionTests(unittest.TestCase):
    def test_model_is_small_cpu_server_model_with_pinned_hash(self):
        self.assertEqual(sprongmotion.MODEL_LICENSE, "Apache-2.0")
        self.assertEqual(sprongmotion.MODEL_SIZE_BYTES, 33337824)
        self.assertEqual(
            sprongmotion.MODEL_SHA256,
            "68fbd311a0d7d75f60508b35254171583c85880e7e124140457b57ac84c5de9d",
        )
        self.assertIn("/f1c84bf/", sprongmotion.MODEL_URL)

    def test_action_prompts_are_fixed_english_phrases(self):
        self.assertIn("walk", sprongmotion._ACTION_PROMPTS)
        self.assertIn("run", sprongmotion._ACTION_PROMPTS)
        self.assertIn("jump", sprongmotion._ACTION_PROMPTS)
        self.assertTrue(all(prompt.isascii() for prompt in sprongmotion._ACTION_PROMPTS.values()))

    def test_model_status_never_advertises_phone_model_downloads(self):
        with patch.object(sprongmotion, "_runner_path", return_value=None):
            with patch.object(sprongmotion, "_is_valid_model", return_value=False):
                status = sprongmotion.model_status()
        self.assertFalse(status["model_downloads_to_phone"])
        self.assertFalse(status["runner_available"])
        self.assertFalse(status["model_download_on_first_use"])

    def test_missing_native_runner_uses_procedural_fallback_without_download(self):
        plan = {"story_seed": 1, "shots": [{"action": "walk", "duration_seconds": 2.0}]}
        with patch.object(sprongmotion, "_runner_path", return_value=None):
            with patch.object(sprongmotion, "ensure_model_downloaded") as download:
                self.assertIsNone(sprongmotion.prepare_motion_bvh(plan, Path("/tmp/firemotion-test")))
                download.assert_not_called()

    def test_invalid_action_is_not_forwarded_to_native_model(self):
        plan = {"story_seed": 1, "shots": [{"action": "unknown-free-text", "duration_seconds": 2.0}]}
        with patch.object(sprongmotion, "_runner_path", return_value="/usr/bin/sprongmotion-runner"):
            with patch.object(sprongmotion, "ensure_model_downloaded") as download:
                self.assertIsNone(sprongmotion.prepare_motion_bvh(plan, Path("/tmp/firemotion-test")))
                download.assert_not_called()

    def test_cpu_model_bvh_timeline_is_validated_and_uses_only_allowlisted_prompt(self):
        plan = {"story_seed": 55, "shots": [{"action": "wave", "duration_seconds": 2.0}]}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            model_file = root / sprongmotion.MODEL_FILENAME
            model_file.write_bytes(b"test placeholder")
            def fake_run(command, **kwargs):
                Path(command[2]).write_text(
                    "HIERARCHY\n" + (" ROOT dummy\n" * 50) +
                    "MOTION\n" + ("0 " * 160),
                    encoding="utf-8",
                )
                Path(command[3]).write_text(json.dumps({
                    "fps": 20, "frame_count": 40, "block_count": 1,
                    "block_start_frames": [0, 40],
                }), encoding="utf-8")
                self.assertIn("a person waves with the right hand", kwargs["input"])
                return type("Result", (), {"returncode": 0, "stdout": "", "stderr": ""})()
            with patch.object(sprongmotion, "_runner_path", return_value="/usr/bin/sprongmotion-runner"):
                with patch.object(sprongmotion, "ensure_model_downloaded", return_value=model_file):
                    with patch.object(sprongmotion.subprocess, "run", side_effect=fake_run):
                        result = sprongmotion.prepare_motion_bvh(plan, root)
            self.assertIsNotNone(result)
            self.assertEqual(result["engine"], "SprongMotion-14M")
            self.assertEqual(result["fps"], 20)
            self.assertEqual(result["block_start_frames"], [0, 40])
            self.assertTrue(Path(result["bvh_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
