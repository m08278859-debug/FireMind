import unittest

from firemotion_story import build_storyboard


class FireMotionStoryTests(unittest.TestCase):
    def test_scenario_becomes_multiple_ordered_shots(self):
        script = """СЦЕНА 1 — Лес
Герой: Рэйвен входит в лес.
Реплика: Где же выход?

СЦЕНА 2 — Лаборатория
Герой бежит к двери и открывает её.
Реплика: Кажется, я нашёл ответ!"""
        board = build_storyboard(script, 20)
        self.assertEqual(board["shot_count"], 4)
        self.assertEqual(board["shots"][0]["environment"], "forest")
        self.assertEqual(board["shots"][1]["environment"], "forest")
        self.assertEqual(board["shots"][2]["environment"], "lab")
        self.assertEqual(board["shots"][0]["action"], "walk")
        self.assertEqual(board["shots"][1]["action"], "present")
        self.assertEqual(board["shots"][2]["action"], "run")
        self.assertEqual(board["shots"][1]["caption"], "Где же выход?")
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
        script = """Сцена 1 — город
Герой идёт по улице.

Сцена 2 — космос
Герой смотрит на планету."""
        first = build_storyboard(script, 12)
        second = build_storyboard(script, 12)
        self.assertEqual(first, second)
        self.assertEqual(first["shots"][1]["environment"], "space")
        self.assertNotEqual(first["shots"][0]["camera"], first["shots"][1]["camera"])

    def test_dialogue_cast_props_and_camera_moves_are_script_specific(self):
        script = """СЦЕНА 1 — СТАРЫЙ ЛЕС
Raven: Кажется, портал снова включился.
Nova: Тогда нам нужно открыть дверь и проверить сундук.
СЦЕНА 2 — ЛАБОРАТОРИЯ
Nova активирует компьютер и изучает карту."""
        board = build_storyboard(script, 24)
        self.assertEqual(board["cast"], ["Raven", "Nova"])
        self.assertIn("portal", board["unique_props"])
        self.assertIn("door", board["unique_props"])
        self.assertIn("chest", board["unique_props"])
        self.assertIn("computer", board["unique_props"])
        self.assertIn("map", board["unique_props"])
        self.assertEqual(board["shots"][0]["speaker"], "Raven")
        self.assertIn("Raven:", board["shots"][0]["caption"])
        self.assertEqual(board["shots"][1]["speaker"], "Nova")
        self.assertEqual(board["shots"][1]["speaker_index"], 1)
        self.assertTrue(all(shot["camera_move"] for shot in board["shots"]))
        self.assertIn("interaction", {shot["beat"] for shot in board["shots"]})

    def test_fall_sneak_and_emotion_are_parsed(self):
        board = build_storyboard(
            """Сцена 1 — лес
Герой крадётся по лесу.
Сцена 2 — пещера
Герой спотыкается и тревожится.""",
            12,
        )
        self.assertIn("sneak", board["unique_actions"])
        self.assertIn("fall", board["unique_actions"])
        self.assertEqual(board["shots"][-1]["expression"], "worried")
        self.assertEqual(board["shots"][-1]["camera"], "low")

    def test_temporal_clauses_become_separate_action_shots(self):
        board = build_storyboard(
            """Сцена 1 — лаборатория
Герой открывает дверь, затем крадётся по коридору, внезапно спотыкается.""",
            12,
        )
        self.assertEqual(board["shot_count"], 3)
        self.assertEqual(
            [shot["action"] for shot in board["shots"]],
            ["open", "sneak", "fall"],
        )
        self.assertEqual([shot["environment"] for shot in board["shots"]], ["lab", "lab", "lab"])

    def test_control_panel_alias_is_detected_as_interactable_prop(self):
        board = build_storyboard(
            "Сцена 1 — лаборатория\nNova: Активирует панель управления.",
            8,
        )
        self.assertIn("control", board["unique_props"])

    def test_script_is_plain_text_and_bounded(self):
        with self.assertRaises(ValueError):
            build_storyboard(" ", 5)
        with self.assertRaises(ValueError):
            build_storyboard("x" * 8001, 5)
        with self.assertRaises(ValueError):
            build_storyboard("Сцена: привет", 3601)


if __name__ == "__main__":
    unittest.main()
