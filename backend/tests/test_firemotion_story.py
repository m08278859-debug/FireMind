import unittest

from firemotion_story import build_storyboard


class FireMotionStoryTests(unittest.TestCase):
    def test_scenario_becomes_multiple_ordered_shots(self):
        script = "Сцена 1 — город\nГерой идёт по улице.\n\nСцена 2 — космос\nГерой смотрит на планету."
Герой: Рэйвен входит в лес.
Реплика: Где же выход?

СЦЕНА 2 — Лаборатория
Герой бежит к двери и открывает её.
Реплика: Кажется, я нашёл ответ!"""
        board = build_storyboard(script, 20)
        self.assertEqual(board["shot_count"], 2)
        self.assertEqual(board["shots"][0]["environment"], "forest")
        self.assertEqual(board["shots"][1]["environment"], "lab")
        self.assertEqual(board["shots"][0]["action"], "walk")
        self.assertEqual(board["shots"][1]["action"], "run")
        self.assertEqual(board["shots"][0]["caption"], "Где же выход?")
        self.assertNotEqual(board["shots"][0]["camera"], board["shots"][1]["camera"])

    def test_plain_prose_splits_into_story_beats(self):
        board = build_storyboard(
            "Герой идёт по улице. Затем он замечает портал и удивляется. "
            "Потом он прыгает внутрь.",
            18,
        )
        self.assertGreaterEqual(board["shot_count"], 3)
        self.assertEqual(board["shots"][1]["environment"], "studio")
        self.assertEqual(board["shots"][1]["action"], "look")
        self.assertEqual(board["shots"][1]["expression"], "surprised")
        self.assertEqual(board["shots"][2]["action"], "jump")

    def test_camera_and_story_variation_are_deterministic(self):
        script = "Сцена 1 — город. Герой идёт по улице.\n\nСцена 2 — космос. Герой смотрит на планету."
        first = build_storyboard(script, 12)
        second = build_storyboard(script, 12)
        self.assertEqual(first, second)
        self.assertEqual(first["shots"][1]["environment"], "space")
        self.assertNotEqual(first["shots"][0]["camera"], first["shots"][1]["camera"])

    def test_script_is_plain_text_and_bounded(self):
        with self.assertRaises(ValueError):
            build_storyboard(" ", 5)
        with self.assertRaises(ValueError):
            build_storyboard("x" * 8001, 5)
        with self.assertRaises(ValueError):
            build_storyboard("Сцена: привет", 3601)


if __name__ == "__main__":
    unittest.main()
