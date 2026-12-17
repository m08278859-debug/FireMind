import os
import unittest
from unittest.mock import patch

from firemotion_router import (
    FireMotionRouteUnavailable,
    firemotion_catalog_status,
    resolve_firemotion_engine,
)


class FireMotionRouterTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "REPLICATE_API_TOKEN": "server-only-test-token",
            "HF_TOKEN": "server-only-hf-token",
            "FIREMOTION_UTHANA_ENABLED": "0",
            "FIREMOTION_AUTO_USE_PAID": "0",
        }, clear=False)
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_auto_routes_editable_3d_to_kimodo_by_default(self):
        self.assertEqual(resolve_firemotion_engine("glb"), "kimodo-3d")
        self.assertEqual(resolve_firemotion_engine("bvh"), "kimodo-3d")

    def test_paid_uthana_is_not_auto_selected_without_two_explicit_switches(self):
        with patch.dict(os.environ, {
            "FIREMOTION_UTHANA_ENABLED": "1",
            "FIREMOTION_AUTO_USE_PAID": "0",
        }):
            self.assertEqual(resolve_firemotion_engine("glb"), "kimodo-3d")
            with self.assertRaises(FireMotionRouteUnavailable):
                resolve_firemotion_engine("fbx")

    def test_paid_uthana_requires_operator_enablement_and_auto_approval(self):
        with patch.dict(os.environ, {
            "FIREMOTION_UTHANA_ENABLED": "1",
            "FIREMOTION_AUTO_USE_PAID": "1",
        }):
            self.assertEqual(resolve_firemotion_engine("glb"), "uthana-3d")
            self.assertEqual(resolve_firemotion_engine("fbx"), "uthana-3d")

    def test_video_format_routes_to_video_renderer(self):
        self.assertEqual(resolve_firemotion_engine("mp4"), "wan-video")

    def test_long_glb_clip_falls_back_to_kimodo_instead_of_truncating(self):
        with patch.dict(os.environ, {
            "FIREMOTION_UTHANA_ENABLED": "1",
            "FIREMOTION_AUTO_USE_PAID": "1",
        }):
            self.assertEqual(resolve_firemotion_engine("glb", duration_seconds=10), "kimodo-3d")

    def test_fbx_duration_limit_is_enforced(self):
        with patch.dict(os.environ, {
            "FIREMOTION_UTHANA_ENABLED": "1",
            "FIREMOTION_AUTO_USE_PAID": "1",
        }):
            with self.assertRaises(FireMotionRouteUnavailable):
                resolve_firemotion_engine("fbx", duration_seconds=10)

    def test_unknown_format_is_rejected(self):
        with self.assertRaises(ValueError):
            resolve_firemotion_engine("exe")

    def test_catalog_lists_only_configured_auto_selectable_formats(self):
        status = firemotion_catalog_status()
        self.assertTrue(status["configured"])
        self.assertIn("glb", status["outputs"])
        self.assertIn("bvh", status["outputs"])
        self.assertIn("mp4", status["outputs"])
        self.assertNotIn("fbx", status["outputs"])


if __name__ == "__main__":
    unittest.main()
