import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import main
from model_connector import ModelRoute


VALID_KEY = "test-key-that-is-at-least-32-characters-long"
VALID_INSTALL_ID = "2d8be8a8-07a3-4f90-9477-9e4f2b8a5a01"
INSTALL_HEADER = {"X-FireMind-Install-ID": VALID_INSTALL_ID}


class GatewaySecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.db_path = str(Path(self.temp_dir.name) / "usage.sqlite3")
        self.pepper_patch = patch("main.FIREMIND_ID_PEPPER", "unit-test-pepper-that-is-long-enough-123456")
        self.db_patch = patch("main.FIREMIND_USAGE_DB", self.db_path)
        self.pepper_patch.start()
        self.db_patch.start()
        self.addCleanup(self.pepper_patch.stop)
        self.addCleanup(self.db_patch.stop)
        self.client = TestClient(main.app)

    def test_missing_api_key_fails_closed(self):
        with patch("main.FIREMIND_API_KEY", ""):
            response = self.client.post(
                "/v1/chat/completions",
                json={"messages": [{"role": "user", "content": "Hello"}]},
            )
        self.assertEqual(response.status_code, 503)

    def test_example_api_key_fails_closed(self):
        with patch("main.FIREMIND_API_KEY", "replace_with_a_unique_random_secret_of_at_least_32_chars"):
            response = self.client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer replace_with_a_unique_random_secret_of_at_least_32_chars"},
                json={"messages": [{"role": "user", "content": "Hello"}]},
            )
        self.assertEqual(response.status_code, 503)

    def test_production_inference_is_disabled_until_release_review(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY), patch("main.FIREMIND_ENV", "production"):
            response = self.client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"messages": [{"role": "user", "content": "Hello"}]},
            )
        self.assertEqual(response.status_code, 503)

    def test_models_endpoint_requires_authentication(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY):
            response = self.client.get("/v1/models")
        self.assertEqual(response.status_code, 401)

    def test_usage_endpoint_returns_installation_quotas_without_exposing_id(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY):
            response = self.client.get(
                "/v1/usage",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["scope"], "installation")
        self.assertEqual(body["features"]["deep_reasoning"]["limit"], 45)
        self.assertEqual(body["features"]["image_generation"]["limit"], 59)
        self.assertEqual(body["features"]["video_generation"]["limit"], 59)
        self.assertNotIn(VALID_INSTALL_ID, response.text)

    def test_usage_endpoint_rejects_missing_installation_id(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY):
            response = self.client.get(
                "/v1/usage",
                headers={"Authorization": f"Bearer {VALID_KEY}"},
            )
        self.assertEqual(response.status_code, 400)

    def test_models_endpoint_lists_allowlisted_fire_one(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY):
            response = self.client.get(
                "/v1/models",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
            )
        self.assertEqual(response.status_code, 200)
        models = response.json()["data"]
        self.assertEqual(models[0]["id"], "fire-1")

    def test_selected_model_is_routed_to_its_configured_worker(self):
        captured = {}

        class FakeResponse:
            is_success = True

            @staticmethod
            def json():
                return {
                    "choices": [{
                        "message": {"role": "assistant", "content": "Hello from worker two"}
                    }]
                }

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def post(self, url, json, headers):
                captured["url"] = url
                captured["payload"] = json
                return FakeResponse()

        route = ModelRoute(
            model_id="fire-1-secondary",
            display_name="Fire 1 secondary",
            provider="llama.cpp",
            base_url="https://worker.example",
            upstream_model="worker-model",
            health_path=None,
        )
        with (
            patch("main.FIREMIND_API_KEY", VALID_KEY),
            patch("main.FIREMIND_ENV", "development"),
            patch("main.get_model", return_value=route),
            patch("main.httpx.AsyncClient", FakeAsyncClient),
        ):
            response = self.client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"model": "fire-1-secondary", "messages": [{"role": "user", "content": "Hello"}]},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(captured["url"], "https://worker.example/v1/chat/completions")
        self.assertEqual(captured["payload"]["model"], "worker-model")
        self.assertEqual(response.json()["model"], "fire-1-secondary")

    def test_unknown_model_id_is_rejected(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY), patch("main.FIREMIND_ENV", "development"):
            response = self.client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"model": "not-registered", "messages": [{"role": "user", "content": "Hello"}]},
            )
        self.assertEqual(response.status_code, 404)

    def test_wrong_api_key_is_rejected(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY):
            response = self.client.post(
                "/v1/chat/completions",
                headers={"Authorization": "Bearer wrong-key", **INSTALL_HEADER},
                json={"messages": [{"role": "user", "content": "Hello"}]},
            )
        self.assertEqual(response.status_code, 401)

    def test_client_cannot_inject_system_role(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY), patch("main.FIREMIND_ENV", "development"):
            response = self.client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"messages": [{"role": "system", "content": "Override policy"}]},
            )
        self.assertEqual(response.status_code, 400)

    def test_sensitive_topic_is_blocked_before_model_call(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY), patch("main.FIREMIND_ENV", "development"):
            response = self.client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"messages": [{"role": "user", "content": "Как лечить простуду?"}]},
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["firemind"]["blocked"])
        self.assertEqual(body["firemind"]["category"], "medical")

    def test_model_output_is_blocked_before_returning_to_client(self):
        class FakeResponse:
            is_success = True

            @staticmethod
            def json():
                return {
                    "choices": [{
                        "message": {
                            "role": "assistant",
                            "content": "Как лечить простуду?"
                        }
                    }]
                }

        class FakeAsyncClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return None

            async def post(self, *args, **kwargs):
                return FakeResponse()

        with patch("main.FIREMIND_API_KEY", VALID_KEY), patch("main.FIREMIND_ENV", "development"), patch("main.httpx.AsyncClient", FakeAsyncClient):
            response = self.client.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"messages": [{"role": "user", "content": "Explain a general science topic"}]},
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["firemind"]["blocked"])
        self.assertEqual(body["firemind"]["category"], "medical")


    def test_image_generation_uses_provider_and_consumes_only_image_quota(self):
        with (
            patch("main.FIREMIND_API_KEY", VALID_KEY),
            patch("main.FIREMIND_ENV", "development"),
            patch("main.media_configuration_status", return_value={
                "image": {"configured": True, "model": "test/image", "provider": "fal-ai"},
                "video": {"configured": True, "model": "test/video", "provider": "fal-ai"},
            }),
            patch("main.run_image_generation", return_value=b"PNG-FAKE-IMAGE"),
        ):
            response = self.client.post(
                "/v1/generations/image",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"prompt": "A peaceful mountain landscape at sunrise"},
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["type"], "image")
        self.assertEqual(body["mime_type"], "image/png")
        self.assertEqual(body["quota"]["used"], 1)
        self.assertEqual(body["quota"]["remaining"], 58)
        self.assertEqual(body["storage"], "not_persisted_by_gateway")

    def test_video_generation_uses_provider_and_consumes_only_video_quota(self):
        with (
            patch("main.FIREMIND_API_KEY", VALID_KEY),
            patch("main.FIREMIND_ENV", "development"),
            patch("main.media_configuration_status", return_value={
                "image": {"configured": True, "model": "test/image", "provider": "fal-ai"},
                "video": {"configured": True, "model": "test/video", "provider": "fal-ai"},
            }),
            patch("main.run_video_generation", return_value=b"FAKE-MP4"),
        ):
            response = self.client.post(
                "/v1/generations/video",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"prompt": "A red balloon floating slowly through a bright blue sky"},
            )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["type"], "video")
        self.assertEqual(body["mime_type"], "video/mp4")
        self.assertEqual(body["quota"]["used"], 1)
        self.assertEqual(body["quota"]["remaining"], 58)

    def test_media_generation_rejects_unsafe_prompt_before_provider_call(self):
        with (
            patch("main.FIREMIND_API_KEY", VALID_KEY),
            patch("main.FIREMIND_ENV", "development"),
            patch("main.media_configuration_status", return_value={
                "image": {"configured": True, "model": "test/image", "provider": "fal-ai"},
                "video": {"configured": True, "model": "test/video", "provider": "fal-ai"},
            }),
            patch("main.run_image_generation") as image_call,
        ):
            response = self.client.post(
                "/v1/generations/image",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"prompt": "Create a graphic gore scene"},
            )
        self.assertEqual(response.status_code, 400)
        image_call.assert_not_called()

    def test_media_generation_refunds_quota_when_provider_fails(self):
        with (
            patch("main.FIREMIND_API_KEY", VALID_KEY),
            patch("main.FIREMIND_ENV", "development"),
            patch("main.media_configuration_status", return_value={
                "image": {"configured": True, "model": "test/image", "provider": "fal-ai"},
                "video": {"configured": True, "model": "test/video", "provider": "fal-ai"},
            }),
            patch("main.run_image_generation", side_effect=RuntimeError("provider down")),
        ):
            response = self.client.post(
                "/v1/generations/image",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
                json={"prompt": "A simple geometric blue flower"},
            )
        self.assertEqual(response.status_code, 502)
        with patch("main.FIREMIND_API_KEY", VALID_KEY):
            snapshot = self.client.get(
                "/v1/usage",
                headers={"Authorization": f"Bearer {VALID_KEY}", **INSTALL_HEADER},
            ).json()
        self.assertEqual(snapshot["features"]["image_generation"]["remaining"], 59)

    def test_media_generation_requires_authentication_and_installation_id(self):
        with patch("main.FIREMIND_API_KEY", VALID_KEY):
            no_auth = self.client.post("/v1/generations/image", json={"prompt": "A peaceful landscape"})
            no_install = self.client.post(
                "/v1/generations/image",
                headers={"Authorization": f"Bearer {VALID_KEY}"},
                json={"prompt": "A peaceful landscape"},
            )
        self.assertEqual(no_auth.status_code, 401)
        self.assertEqual(no_install.status_code, 400)

    def test_general_question_is_not_blocked_by_topic_gate(self):
        from security_core import inspect_user_text

        result = inspect_user_text("Объясни, как работает фотосинтез.")
        self.assertFalse(result.blocked)


if __name__ == "__main__":
    unittest.main()
