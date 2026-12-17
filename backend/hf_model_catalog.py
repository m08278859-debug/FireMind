"""Dynamic, allowlisted chat-model catalog from Hugging Face Inference Providers.

The Hub stores model weights; this module talks to the Hugging Face router,
which selects an actual inference provider for each listed chat model.
Only model IDs returned by the authenticated router catalog are routable.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from typing import Any

import httpx

from model_connector import ModelRoute

ROUTER_BASE_URL = "https://router.huggingface.co"
ROUTER_MODELS_URL = f"{ROUTER_BASE_URL}/v1/models"
_PUBLIC_ID_PREFIX = "hf:"
_MODEL_ID_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*(?:/[A-Za-z0-9._-]+)*$"
)
_CACHE_TTL_SECONDS = 300
_ERROR_CACHE_TTL_SECONDS = 30
_MAX_MODELS = 500


class HuggingFaceModelCatalog:
    """Fetch and cache the models actually exposed by the HF chat router."""

    def __init__(self) -> None:
        self._model_ids: tuple[str, ...] = ()
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    @staticmethod
    def _enabled() -> bool:
        return os.getenv("HF_CHAT_CATALOG_ENABLED", "true").strip().lower() in {
            "1", "true", "yes", "on"
        }

    @staticmethod
    def _token() -> str:
        return os.getenv("HF_TOKEN", "").strip()

    async def _refresh(self, *, force: bool = False) -> tuple[str, ...]:
        token = self._token()
        if not self._enabled() or not token:
            return ()

        now = time.monotonic()
        if not force and now < self._expires_at:
            return self._model_ids

        async with self._lock:
            now = time.monotonic()
            if not force and now < self._expires_at:
                return self._model_ids

            try:
                async with httpx.AsyncClient(timeout=httpx.Timeout(12.0, connect=5.0)) as client:
                    response = await client.get(
                        ROUTER_MODELS_URL,
                        headers={"Authorization": f"Bearer {token}"},
                    )
                response.raise_for_status()
                payload: Any = response.json()
                raw_models = payload.get("data") if isinstance(payload, dict) else None
                if not isinstance(raw_models, list):
                    raise ValueError("Hugging Face router returned an invalid model catalog")

                found: list[str] = []
                for item in raw_models:
                    if not isinstance(item, dict):
                        continue
                    model_id = item.get("id")
                    if (
                        isinstance(model_id, str)
                        and len(model_id) <= 200
                        and _MODEL_ID_RE.fullmatch(model_id)
                    ):
                        found.append(model_id)

                self._model_ids = tuple(sorted(set(found))[:_MAX_MODELS])
                self._expires_at = time.monotonic() + _CACHE_TTL_SECONDS
            except (httpx.HTTPError, ValueError, TypeError):
                # Keep the last known list during a short router outage; model
                # execution still authenticates with the current server token.
                self._expires_at = time.monotonic() + _ERROR_CACHE_TTL_SECONDS

            return self._model_ids

    async def public_models(self) -> list[dict[str, str]]:
        model_ids = await self._refresh()
        return [
            {
                "id": f"{_PUBLIC_ID_PREFIX}{model_id}",
                "object": "model",
                "owned_by": "huggingface",
                "display_name": model_id,
                "provider": "Hugging Face Inference Providers",
            }
            for model_id in model_ids
        ]

    async def get_route(self, public_model_id: str | None) -> ModelRoute | None:
        if not isinstance(public_model_id, str) or not public_model_id.startswith(_PUBLIC_ID_PREFIX):
            return None

        token = self._token()
        if not self._enabled() or not token:
            return None

        upstream_model = public_model_id[len(_PUBLIC_ID_PREFIX):]
        if upstream_model not in await self._refresh():
            return None

        # The destination host is a fixed Hugging Face router URL. The client
        # cannot provide a URL or arbitrary upstream model name.
        return ModelRoute(
            model_id=public_model_id,
            display_name=upstream_model,
            provider="Hugging Face Inference Providers",
            base_url=ROUTER_BASE_URL,
            upstream_model=upstream_model,
            api_key_env="HF_TOKEN",
            health_path=None,
        )


hf_model_catalog = HuggingFaceModelCatalog()
