import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from model_connector import ModelRegistry, ModelRoute


class ModelRegistryTests(unittest.TestCase):
    def test_default_registry_contains_fire_one(self):
        from model_connector import list_models

        models = list_models()
        self.assertEqual(models["data"][0]["id"], "fire-1")
        self.assertEqual(models["data"][0]["provider"], "llama.cpp")

    def test_unknown_model_is_not_routable(self):
        from model_connector import get_model

        with self.assertRaises(KeyError):
            get_model("not-registered")

    def test_remote_http_endpoint_is_rejected(self):
        raw = {
            "default_model": "remote",
            "models": [{
                "id": "remote",
                "base_url": "http://example.com",
                "upstream_model": "model",
                "enabled": True
            }]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "models.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaises(ValueError):
                ModelRegistry.load(path)

    def test_remote_https_endpoint_is_allowed_and_secret_stays_server_side(self):
        raw = {
            "default_model": "hf:demo",
            "models": [{
                "id": "hf:demo",
                "display_name": "Demo model",
                "provider": "huggingface-inference",
                "base_url": "https://router.huggingface.co/v1",
                "upstream_model": "org/model",
                "api_key_env": "HF_TOKEN",
                "health_path": None,
                "enabled": True
            }]
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "models.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            loaded = ModelRegistry.load(path)
            route = loaded.get()
            with patch.dict(os.environ, {"HF_TOKEN": "server-only-secret"}):
                self.assertEqual(route.headers()["Authorization"], "Bearer server-only-secret")
            self.assertNotIn("server-only-secret", json.dumps(loaded.public_models()))


if __name__ == "__main__":
    unittest.main()
