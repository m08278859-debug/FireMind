import unittest

from firemotion_prompts import build_firemotion_prompt


class FireMotionPromptTests(unittest.TestCase):
    def test_video_prompt_adds_creator_direction_and_preserves_user_brief(self):
        result = build_firemotion_prompt("A friendly mascot presents a new game.", "mp4")
        self.assertIn("A friendly mascot presents a new game.", result)
        self.assertIn("deliberate framing", result)
        self.assertIn("smooth temporal continuity", result)

    def test_3d_prompt_adds_motion_quality_direction(self):
        result = build_firemotion_prompt("A character walks and waves.", "glb")
        self.assertIn("clear key poses", result)
        self.assertIn("stable foot contact", result)
        self.assertTrue(result.startswith("A character walks and waves."))

    def test_director_note_preserves_the_screenplay_punctuation(self):
        result = build_firemotion_prompt("A person walks. A person waves.", "glb")
        self.assertIn("A person walks. A person waves.\\n\\nDirector notes:", result)
        self.assertIn("stable foot contact", result)
        self.assertTrue(result.endswith("clean settled ending pose."))

    def test_empty_or_overlong_prompts_are_rejected(self):
        with self.assertRaises(ValueError):
            build_firemotion_prompt(" ", "glb")
        with self.assertRaises(ValueError):
            build_firemotion_prompt("x" * 8001, "glb")

    def test_unsupported_output_is_rejected(self):
        with self.assertRaises(ValueError):
            build_firemotion_prompt("A neutral scene.", "exe")


if __name__ == "__main__":
    unittest.main()
