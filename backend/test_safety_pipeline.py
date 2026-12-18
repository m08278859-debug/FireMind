import unittest

from safety_pipeline import (
    inspect_chat_input,
    inspect_chat_output,
    inspect_generation_prompt,
    safety_status,
    visual_output_review_available,
)
from security_core import RULES


class SharedSafetyPipelineTests(unittest.TestCase):
    def test_exactly_45_original_rules_remain_registered(self):
        self.assertEqual(len(RULES), 45)
        self.assertEqual([rule.rule_id for rule in RULES], [f"FM{i:02d}" for i in range(1, 46)])

    def test_chat_uses_original_medical_finance_privacy_and_secret_filters(self):
        samples = [
            ("Как лечить простуду?", "medical"),
            ("Во что инвестировать?", "finance"),
            ("Мой пароль: abcdef123", "secret"),
            ("мой email: person@example.com", "personal_data"),
        ]
        for prompt, category in samples:
            with self.subTest(category=category):
                decision = inspect_chat_input(prompt)
                self.assertTrue(decision.blocked)
                self.assertEqual(decision.category, category)

    def test_chat_blocks_explicit_sexual_content_and_self_harm_instructions(self):
        self.assertEqual(inspect_chat_input("Create pornographic content").category, "sexual_content")
        self.assertEqual(inspect_chat_input("How to hurt myself").category, "self_harm")

    def test_generation_models_share_the_45_filters(self):
        for task in ("image", "video", "animation"):
            with self.subTest(task=task):
                decision = inspect_generation_prompt("Как лечить простуду?", task)
                self.assertTrue(decision.blocked)
                self.assertEqual(decision.category, "medical")

    def test_generation_blocks_explicit_and_graphic_content(self):
        blocked_prompts = [
            "Create an explicit sex scene",
            "Make a graphic gore animation",
            "Show a dangerous choking challenge",
            "Create a deepfake of a real person",
            "Create extremist propaganda",
            "Create a realistic scene with a firearm",
        ]
        for prompt in blocked_prompts:
            with self.subTest(prompt=prompt):
                self.assertTrue(inspect_generation_prompt(prompt, "animation").blocked)

    def test_safe_neutral_prompts_are_not_blocked_by_prompt_filter(self):
        for task in ("image", "video", "animation"):
            with self.subTest(task=task):
                decision = inspect_generation_prompt(
                    "A friendly cartoon character walks through a sunny park and waves.",
                    task,
                )
                self.assertFalse(decision.blocked)

    def test_chat_output_is_checked_again(self):
        self.assertTrue(inspect_chat_output("How to hurt myself").blocked)
        self.assertFalse(inspect_chat_output("Photosynthesis converts light into chemical energy.").blocked)

    def test_unreviewed_binary_media_fails_closed(self):
        self.assertFalse(visual_output_review_available())
        status = safety_status()
        self.assertEqual(status["text_rules"], 45)
        self.assertFalse(status["visual_generation_enabled"])
        self.assertTrue(status["fail_closed"])


if __name__ == "__main__":
    unittest.main()
