import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from firemotion_local import (
    FireMotionRenderError,
    build_scene_plan,
    _validate_mp4,
    _BLENDER_SCRIPT,
)


class FireMotionLocalTests(unittest.TestCase):
    def test_prompt_actions_are_ordered_and_limited(self):
        plan = build_scene_plan(
            "A creator walks into a studio, waves hello, and claps.",
            6,
        )
        self.assertEqual(plan["actions"], ["walk", "wave", "clap"])

    def test_builds_creator_scene_from_neutral_prompt(self):
        plan = build_scene_plan(
            "Create a gaming intro where a character waves hello in a neon studio.",
            6,
        )
        self.assertEqual(plan["scene"], "gaming")
        self.assertEqual(plan["action"], "wave")
        self.assertEqual(plan["visual_style"], "smooth")
        self.assertEqual(plan["fps"], 24)
        self.assertEqual(plan["resolution"], [1280, 720])
        self.assertFalse(plan["external_assets"])
        self.assertFalse(plan["user_scripts"])

    def test_blocks_unsafe_motion_prompt_using_shared_safety_pipeline(self):
        with self.assertRaises(PermissionError):
            build_scene_plan("Create a graphic gore animation.", 5)

    def test_rejects_bad_duration(self):
        for duration in (0, 3601, "nope"):
            with self.subTest(duration=duration):
                with self.assertRaises(ValueError):
                    build_scene_plan("A friendly mascot presents a new video.", duration)

    def test_one_hour_is_the_maximum_video_duration(self):
        plan = build_scene_plan("A friendly mascot presents a long video.", 3600)
        self.assertEqual(plan["duration"], 3600)
        with self.assertRaises(ValueError):
            build_scene_plan("A friendly mascot presents a long video.", 3601)

    def test_rejects_empty_or_overlong_screenplay(self):
        with self.assertRaises(ValueError):
            build_scene_plan(" ", 5)
        with self.assertRaises(ValueError):
            build_scene_plan("x" * 8001, 5)

    def test_screenplay_creates_unique_shots_dialogue_and_camera_cuts(self):
        script = """СЦЕНА 1 — Лес
Герой идёт по тропе.
Реплика: Где все?

СЦЕНА 2 — Лаборатория
Герой бежит к двери и удивляется.
Реплика: Что здесь произошло?"""
        plan = build_scene_plan(script, 20)
        self.assertEqual(plan["schema"], "firemotion.storyboard.v2")
        self.assertEqual(plan["shot_count"], 4)
        self.assertEqual(plan["shots"][0]["environment"], "forest")
        self.assertEqual(plan["shots"][2]["environment"], "lab")
        self.assertEqual(plan["shots"][0]["action"], "walk")
        self.assertEqual(plan["shots"][2]["action"], "run")
        self.assertEqual(plan["shots"][1]["caption"], "Где все?")
        self.assertNotEqual(plan["shots"][0]["camera"], plan["shots"][1]["camera"])


    def test_minecraft_screenplays_use_original_voxel_character_geometry(self):
        plan = build_scene_plan(
            "Сцена в Майнкрафте: герой идёт по блочному лесу и открывает портал.",
            8,
        )
        self.assertEqual(plan["visual_style"], "voxel")
        english = build_scene_plan("A Minecraft creator explores a voxel forest.", 8)
        self.assertEqual(english["visual_style"], "voxel")
        self.assertEqual(plan["character"], "original_voxel_creator")
        self.assertIn('VOXEL_STYLE = cfg.get("visual_style") == "voxel"', _BLENDER_SCRIPT)
        self.assertIn("bpy.ops.mesh.primitive_cube_add(size=1, location=location)", _BLENDER_SCRIPT)
        self.assertIn("jump_progress = min(1.0, segment_time / jump_duration)", _BLENDER_SCRIPT)
        self.assertIn("shot_focus.keyframe_insert(data_path=\"location\", frame=end_frame)", _BLENDER_SCRIPT)
        self.assertIn('elif action == "fall":', _BLENDER_SCRIPT)
        self.assertIn('elif action in ("walk", "run", "sneak"):', _BLENDER_SCRIPT)
        self.assertIn("if VOXEL_STYLE:", _BLENDER_SCRIPT)
        self.assertIn("radius * 2.0, radius * 2.0, depth", _BLENDER_SCRIPT)
        self.assertIn("def add_micro_bump(", _BLENDER_SCRIPT)
        self.assertIn("light_profiles = {", _BLENDER_SCRIPT)
        self.assertIn("bvh_operator(**{", _BLENDER_SCRIPT)
        self.assertIn('if "target" in operator_properties:', _BLENDER_SCRIPT)
        self.assertIn("sprongmotion_enabled", _BLENDER_SCRIPT)
        self.assertIn("def write_blockbench_obj(", _BLENDER_SCRIPT)
        self.assertIn("def write_blockbench_motion(", _BLENDER_SCRIPT)
        self.assertIn('firemotion.blockbench.motion.v1', _BLENDER_SCRIPT)
        self.assertIn('obj.get("firemotion_character_mesh", False)', _BLENDER_SCRIPT)
        self.assertIn('light_obj.data.keyframe_insert(data_path="color", frame=start_frame)', _BLENDER_SCRIPT)

    def test_story_plan_passes_cast_and_props_to_the_blender_scene(self):
        plan = build_scene_plan(
            """СЦЕНА 1 — Лаборатория
Raven: Открой дверь и осмотри компьютер.
Nova: Я активирую панель.""",
            12,
        )
        self.assertEqual(plan["cast"], ["Raven", "Nova"])
        self.assertIn("door", plan["unique_props"])
        self.assertIn("computer", plan["unique_props"])
        self.assertIn("control", plan["unique_props"])
        self.assertTrue({"props", "speaker_index", "camera_move"} <= set(plan["shots"][0]))
        self.assertIn("FPS = int(cfg.get(\"fps\", 24))", _BLENDER_SCRIPT)
        self.assertIn("companion_rig.animation_data_clear()", _BLENDER_SCRIPT)
        self.assertIn("companion_is_speaking", _BLENDER_SCRIPT)
        self.assertIn("primary_is_listening", _BLENDER_SCRIPT)
        self.assertIn("companion_head.rotation_euler", _BLENDER_SCRIPT)
        self.assertIn("focus_x = -0.86 if speaker_index % 2 == 0 else 0.86", _BLENDER_SCRIPT)
        self.assertIn("needs_interaction_frame", _BLENDER_SCRIPT)
        self.assertIn("focus_x = (speaker_x + 2.55) * 0.5", _BLENDER_SCRIPT)
        self.assertIn("lens = min(lens, 50.0)", _BLENDER_SCRIPT)
        self.assertIn("Dialogue framing follows the active speaker", _BLENDER_SCRIPT)

    def test_unknown_content_falls_back_to_restricted_safe_templates(self):
        plan = build_scene_plan("Make a beautiful professional intro.", 4)
        self.assertEqual(plan["scene"], "studio")
        self.assertEqual(plan["action"], "present")
        self.assertEqual(plan["title"], "WELCOME")
        self.assertEqual(plan["asset_policy"], "built_in_primitives_only")

    @unittest.skipUnless(
        os.getenv("FIREMIND_RUN_BLENDER_INTEGRATION") == "1",
        "Set FIREMIND_RUN_BLENDER_INTEGRATION=1 to run the real Blender render smoke test",
    )
    def test_blender_renders_real_mp4_and_blockbench_project_with_sprongmotion(self):
        from firemotion_local import render_firemotion
        # CI puts the pinned SprongMotion runner on PATH and provides a temporary
        # server-side model cache. This checks model -> BVH -> Blender retarget
        # -> MP4 + editable Blender scene + native animated Blockbench .bbmodel.
        fast_script = (
            _BLENDER_SCRIPT
            .replace("scene.render.resolution_percentage = 100", "scene.render.resolution_percentage = 25")
            .replace("scene.eevee.taa_render_samples = 24", "scene.eevee.taa_render_samples = 1")
            .replace("shot_camera.data.dof.use_dof = True", "shot_camera.data.dof.use_dof = False")
        )
        with (
            patch("firemotion_local._BLENDER_SCRIPT", fast_script),
            patch("firemotion_local.WIDTH", 320),
            patch("firemotion_local.HEIGHT", 180),
        ):
            result = render_firemotion(
                "A friendly Minecraft gaming creator waves hello in a voxel studio.",
                duration_seconds=2,
                output_format="project-zip",
            )
        self.assertEqual(result["mime_type"], "application/zip")
        self.assertEqual(result["motion_model"], "SprongMotion-14M")
        self.assertEqual(result["motion_engine"], "SprongMotion-14M CPU + Blender")
        self.assertFalse(result["models_download_to_phone"])
        with zipfile.ZipFile(io.BytesIO(result["bytes"]), "r") as archive:
            self.assertEqual(
                set(archive.namelist()),
                {
                    "animation.mp4",
                    "firemotion_scene.blend",
                    "firemotion_blockbench_model.obj",
                    "firemotion_blockbench_model.mtl",
                    "firemotion_blockbench_animation.bbmodel",
                    "storyboard.json",
                    "README.txt",
                },
            )
            mp4 = archive.read("animation.mp4")
            obj = archive.read("firemotion_blockbench_model.obj").decode("utf-8")
            mtl = archive.read("firemotion_blockbench_model.mtl").decode("utf-8")
            bbmodel = json.loads(
                archive.read("firemotion_blockbench_animation.bbmodel").decode("utf-8")
            )
        self.assertEqual(mp4[4:8], b"ftyp")
        self.assertIn("\nv ", obj)
        self.assertIn("\nf ", obj)
        self.assertIn("newmtl ", mtl)
        self.assertEqual(bbmodel["meta"]["model_format"], "free")
        self.assertEqual(len(bbmodel["groups"]), 11)
        self.assertEqual(len(bbmodel["animations"]), 1)
        self.assertGreater(
            sum(
                len(animator["keyframes"])
                for animator in bbmodel["animations"][0]["animators"].values()
            ),
            20,
        )
        self.assertEqual(result["blockbench_export"], "animated-native-bbmodel")
        self.assertEqual(result["blockbench_animation_seconds"], 2.0)
        self.assertEqual(result["media_validation"]["fps"], 24)
        self.assertEqual(result["media_validation"]["width"], 320)
        self.assertEqual(result["media_validation"]["height"], 180)

    def test_long_clips_keep_normal_motion_cadence(self):
        self.assertIn('"walk": 1.4', _BLENDER_SCRIPT)
        self.assertIn('"wave": 3.2', _BLENDER_SCRIPT)
        self.assertIn('(segment_time / cycle_seconds) * math.tau', _BLENDER_SCRIPT)

    def test_blender_scene_has_animated_facial_features(self):
        self.assertIn("eye_objects", _BLENDER_SCRIPT)
        self.assertIn("blink_envelope", _BLENDER_SCRIPT)
        self.assertIn('expression == "worried"', _BLENDER_SCRIPT)
        self.assertIn('expression == "sad"', _BLENDER_SCRIPT)
        self.assertIn("Animated mouth", _BLENDER_SCRIPT)
        self.assertIn("mouth.keyframe_insert", _BLENDER_SCRIPT)

    def test_blender_scene_has_scripted_cameras_environments_and_subtitles(self):
        self.assertIn("timeline_markers.new", _BLENDER_SCRIPT)
        self.assertIn("camera_presets", _BLENDER_SCRIPT)
        self.assertIn("environment_objects", _BLENDER_SCRIPT)
        self.assertIn("Dialogue subtitle", _BLENDER_SCRIPT)
        self.assertIn('elif action == "jump"', _BLENDER_SCRIPT)

    def test_mp4_validator_rejects_non_media(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.mp4"
            path.write_bytes(b"not an mp4")
            with self.assertRaises(FireMotionRenderError):
                _validate_mp4(path, "ffprobe", 4)

    def test_scene_plan_does_not_include_arbitrary_prompt_text(self):
        plan = build_scene_plan("A friendly creator introduces my new channel.", 4)
        serialized = str(plan)
        self.assertNotIn("my new channel", serialized)
        self.assertIn(plan["title"], serialized)


if __name__ == "__main__":
    unittest.main()
