"""Allowlisted model routing for local llama.cpp and OpenAI-compatible providers.

Routes are operator-controlled configuration, never supplied by an app request.
The client can choose only an ID exposed by GET /v1/models.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlsplit


_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_ENV_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")


@dataclass(frozen=True)
class ModelRoute:
    model_id: str
    display_name: str
    provider: str
    base_url: str
    upstream_model: str
    api_key_env: str = ""
    health_path: str | None = "/health"

    def headers(self) -> dict[str, str]:
        result = {"Content-Type": "application/json"}
        if self.api_key_env:
            token = os.getenv(self.api_key_env, "").strip()
            if not token:
                raise RuntimeError("The selected model provider is not configured")
            result["Authorization"] = f"Bearer {token}"
        return result


class ModelRegistry:
    def __init__(self, routes: list[ModelRoute], default_model: str):
        self._routes = {route.model_id: route for route in routes}
        if not self._routes:
            raise ValueError("At least one enabled model route is required")
        if default_model not in self._routes:
            raise ValueError("default_model must refer to an enabled model")
        self.default_model = default_model

    @classmethod
    def load(cls, config_path: Path) -> "ModelRegistry":
        if not config_path.exists():
            # Backward-compatible fallback for deployments that have not yet
            # mounted the model registry file.
            return cls(
                [ModelRoute(
                    model_id="fire-1",
                    display_name="Fire 1",
                    provider="llama.cpp",
                    base_url=os.getenv("LLAMA_SERVER_URL", "http://127.0.0.1:8080").rstrip("/"),
                    upstream_model="fire-1",
                )],
                "fire-1",
            )

        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValueError("Model registry configuration is invalid") from exc

        if not isinstance(raw, dict) or not isinstance(raw.get("models"), list):
            raise ValueError("Model registry must contain a models array")

        routes: list[ModelRoute] = []
        seen_ids: set[str] = set()
        for item in raw["models"]:
            if not isinstance(item, dict) or item.get("enabled", True) is not True:
                continue
            model_id = item.get("id")
            display_name = item.get("display_name", model_id)
            provider = item.get("provider", "openai-compatible")
            base_url = item.get("base_url")
            upstream_model = item.get("upstream_model", model_id)
            api_key_env = item.get("api_key_env", "")
            health_path = item.get("health_path", "/health")

            if not isinstance(model_id, str) or not _ID_RE.fullmatch(model_id):
                raise ValueError("Model registry contains an invalid model ID")
            if model_id in seen_ids:
                raise ValueError("Model registry contains a duplicate model ID")
            seen_ids.add(model_id)
            if not isinstance(display_name, str) or not display_name.strip() or len(display_name) > 80:
                raise ValueError("Model display_name must contain 1 to 80 characters")
            if not isinstance(provider, str) or not provider.strip() or len(provider) > 40:
                raise ValueError("Model provider is invalid")
            if not isinstance(upstream_model, str) or not upstream_model.strip() or len(upstream_model) > 200:
                raise ValueError("Model upstream_model is invalid")
            if not isinstance(api_key_env, str) or (api_key_env and not _ENV_RE.fullmatch(api_key_env)):
                raise ValueError("Model api_key_env must be an environment variable name")
            if health_path is not None and (
                not isinstance(health_path, str) or not health_path.startswith("/") or "://" in health_path
            ):
                raise ValueError("Model health_path must be a local path or null")

            if not isinstance(base_url, str):
                raise ValueError("Model base_url must be a URL string")
            parsed = urlsplit(base_url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                raise ValueError("Model base_url must be an absolute HTTP(S) URL")
            if parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError("Model base_url cannot contain credentials, query, or fragment")
            # Plain HTTP is permitted only for local/private service-to-service
            # traffic. Public model providers must use HTTPS.
            if parsed.scheme == "http" and parsed.hostname not in {
                "localhost", "127.0.0.1", "::1", "llama", "host.docker.internal"
            } and not parsed.hostname.endswith(".internal"):
                raise ValueError("Remote model providers must use HTTPS")

            routes.append(ModelRoute(
                model_id=model_id,
                display_name=display_name.strip(),
                provider=provider.strip(),
                base_url=base_url.rstrip("/"),
                upstream_model=upstream_model.strip(),
                api_key_env=api_key_env,
                health_path=health_path,
            ))

        default_model = raw.get("default_model")
        if not isinstance(default_model, str):
            raise ValueError("Model registry default_model is required")
        return cls(routes, default_model)

    def get(self, model_id: str | None = None) -> ModelRoute:
        selected = model_id or self.default_model
        route = self._routes.get(selected)
        if route is None:
            raise KeyError(selected)
        return route

    def public_models(self) -> list[dict[str, str]]:
        return [
            {
                "id": route.model_id,
                "object": "model",
                "owned_by": "firemind",
                "display_name": route.display_name,
                "provider": route.provider,
            }
            for route in self._routes.values()
            if not route.api_key_env or os.getenv(route.api_key_env, "").strip()
        ]


_CONFIG_PATH = Path(os.getenv(
    "FIREMIND_MODEL_CONFIG",
    str(Path(__file__).with_name("model_routes.json")),
))
registry = ModelRegistry.load(_CONFIG_PATH)


def get_model(model_id: str | None = None) -> ModelRoute:
    return registry.get(model_id)


def list_models() -> dict[str, Any]:
    return {"object": "list", "data": registry.public_models()}
