import unittest
from unittest.mock import patch

from firemotion_router import (
    FireMotionRouteUnavailable,
    firemotion_catalog_status,
    resolve_firemotion_engine,
)


class FireMotionRouterTests(unittest.TestCase):
    def test_mp4_and_project_zip_use_the_same_free_blender_engine(self):
        with patch("firemotion_router.renderer_status", return_value={
            "configured": True, "formats": ["mp4", "project-zip"],
            "paid_providers": False, "external_inference": False,
        }):
            self.assertEqual(resolve_firemotion_engine("mp4", 5), "blender-local")
            self.assertEqual(resolve_firemotion_engine("project-zip", 5), "blender-local")

    def test_router_reports_no_paid_or_external_provider(self):
        with patch("firemotion_router.renderer_status", return_value={
            "configured": True, "formats": ["mp4", "project-zip"],
            "paid_providers": False, "external_inference": False,
        }):
            status = firemotion_catalog_status()
        self.assertFalse(status["paid_auto_routing"])
        self.assertFalse(status["external_inference"])
        self.assertFalse(status["engines"]["blender_local"]["paid_or_metered_provider"])

    def test_unknown_or_old_paid_formats_are_rejected(self):
        with patch("firemotion_router.renderer_status", return_value={
            "configured": True, "formats": ["mp4", "project-zip"],
        }):
            for output in ("glb", "bvh", "fbx", "gif", "exe"):
                with self.subTest(output=output):
                    with self.assertRaises(ValueError):
                        resolve_firemotion_engine(output, 5)

    def test_one_hour_video_and_30_hour_render_window_are_supported(self):
        with patch("firemotion_router.renderer_status", return_value={
            "configured": True, "formats": ["mp4", "project-zip"],
        }):
            self.assertEqual(resolve_firemotion_engine("mp4", 3600), "blender-local")
            with self.assertRaises(ValueError):
                resolve_firemotion_engine("mp4", 3601)

    def test_missing_blender_fails_closed(self):
        with patch("firemotion_router.renderer_status", return_value={
            "configured": False, "formats": [],
        }):
            with self.assertRaises(FireMotionRouteUnavailable):
                resolve_firemotion_engine("mp4", 5)


if __name__ == "__main__":
    unittest.main()
