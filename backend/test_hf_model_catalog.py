import os
import unittest
from unittest.mock import patch

from hf_model_catalog import HuggingFaceModelCatalog, ROUTER_MODELS_URL


class FakeResponse:
    def __init__(self, payload, status_error=None):
        self.payload = payload
        self.status_error = status_error

    def raise_for_status(self):
        if self.status_error:
            raise self.status_error

    def json(self):
        return self.payload


class FakeAsyncClient:
    response = FakeResponse({"data": []})
    requested_url = None
    requested_headers = None

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def get(self, url, headers=None):
        type(self).requested_url = url
        type(self).requested_headers = headers
        return type(self).response


class HuggingFaceCatalogTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.catalog = HuggingFaceModelCatalog()
        self.client_patcher = patch("hf_model_catalog.httpx.AsyncClient", FakeAsyncClient)
        self.client_patcher.start()
        self.addCleanup(self.client_patcher.stop)
        FakeAsyncClient.response = FakeResponse({
            "data": [
                {"id": "Qwen/Qwen2.5-7B-Instruct"},
                {"id": "meta-llama/Llama-3.1-8B-Instruct"},
                {"id": "not a valid model id"},
                {"id": "Qwen/Qwen2.5-7B-Instruct"},
                {"id": 123},
            ]
        })

    async def test_no_token_means_no_remote_catalog(self):
        with patch.dict(os.environ, {"HF_TOKEN": "", "HF_CHAT_CATALOG_ENABLED": "true"}):
            self.assertEqual(await self.catalog.public_models(), [])

    async def test_catalog_lists_only_valid_deduplicated_router_ids(self):
        with patch.dict(os.environ, {"HF_TOKEN": "server-only-test-token", "HF_CHAT_CATALOG_ENABLED": "true"}):
            models = await self.catalog.public_models()

        self.assertEqual(
            [item["id"] for item in models],
            [
                "hf:Qwen/Qwen2.5-7B-Instruct",
                "hf:meta-llama/Llama-3.1-8B-Instruct",
            ],
        )
        self.assertEqual(FakeAsyncClient.requested_url, ROUTER_MODELS_URL)
        self.assertEqual(
            FakeAsyncClient.requested_headers,
            {"Authorization": "Bearer server-only-test-token"},
        )
        self.assertNotIn("server-only-test-token", repr(models))

    async def test_selected_router_model_uses_fixed_https_router(self):
        with patch.dict(os.environ, {"HF_TOKEN": "server-only-test-token", "HF_CHAT_CATALOG_ENABLED": "true"}):
            route = await self.catalog.get_route("hf:Qwen/Qwen2.5-7B-Instruct")

        self.assertIsNotNone(route)
        self.assertEqual(route.base_url, "https://router.huggingface.co")
        self.assertEqual(route.upstream_model, "Qwen/Qwen2.5-7B-Instruct")
        self.assertEqual(route.api_key_env, "HF_TOKEN")
        self.assertIsNone(route.health_path)
        self.assertNotIn("server-only-test-token", repr(route))

    async def test_arbitrary_model_or_url_cannot_be_routed(self):
        with patch.dict(os.environ, {"HF_TOKEN": "server-only-test-token", "HF_CHAT_CATALOG_ENABLED": "true"}):
            self.assertIsNone(await self.catalog.get_route("hf:attacker/model"))
            self.assertIsNone(await self.catalog.get_route("https://example.com"))

    async def test_disabled_catalog_is_not_routable(self):
        with patch.dict(os.environ, {"HF_TOKEN": "server-only-test-token", "HF_CHAT_CATALOG_ENABLED": "false"}):
            self.assertEqual(await self.catalog.public_models(), [])
            self.assertIsNone(await self.catalog.get_route("hf:Qwen/Qwen2.5-7B-Instruct"))


if __name__ == "__main__":
    unittest.main()
