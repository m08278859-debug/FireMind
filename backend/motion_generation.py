"""Cloud text-to-motion adapter for FireMotion.

The Replicate token is server-only. No model weights are downloaded to Android.
The pinned model version is an unofficial community deployment of NVIDIA Kimodo.
"""
from __future__ import annotations

import asyncio
import os
from urllib.parse import urlparse
from typing import Any

import httpx

REPLICATE_API = "https://api.replicate.com/v1"
DEFAULT_KIMODO_VERSION = "17111248e89aa145d768cc1e5f7baae228f69d854b996b860becfee287379545"
MAX_MOTION_BYTES = 30 * 1024 * 1024

# Keep supported actions deliberately non-violent for this teen-facing app.
_UNSAFE_MOTION_TERMS = (
    "weapon", "firearm", "gun", "rifle", "pistol", "knife", "sword",
    "shoot", "stab", "attack", "assault", "fight", "fighting", "punch",
    "kick", "combat", "battle", "shooting", "оруж", "пистолет", "винтов",
    "нож", "меч", "стрел", "драк", "напад", "удар", "бой", "атака",
)


class MotionProviderNotConfigured(RuntimeError):
    pass


class MotionProviderError(RuntimeError):
    pass


def motion_configuration_status() -> dict[str, Any]:
    token_ready = bool(os.getenv("REPLICATE_API_TOKEN", "").strip())
    version = os.getenv("FIREMOTION_KIMODO_VERSION", DEFAULT_KIMODO_VERSION).strip()
    return {
        "configured": token_ready and bool(version),
        "provider": "Replicate",
        "model": "sprited/kimodo",
        "version": version,
        "formats": ["glb", "bvh"],
        "note": (
            "Cloud 3D skeletal motion. GLB/BVH output; a generated skeleton still "
            "needs retargeting to a production character rig."
        ),
    }


def blocked_motion_prompt_reason(prompt: str) -> str | None:
    normalized = " ".join(prompt.casefold().split())
    if any(term in normalized for term in _UNSAFE_MOTION_TERMS):
        return "В этой версии FireMotion доступны нейтральные движения, жесты, ходьба и танцы."
    return None


def _safe_api_url(value: str) -> bool:
    parsed = urlparse(value)
    return parsed.scheme == "https" and parsed.hostname == "api.replicate.com" and not parsed.username and not parsed.password


def _collect_file_urls(value: Any) -> list[str]:
    found: list[str] = []
    if isinstance(value, str):
        if value.startswith("https://"):
            found.append(value)
    elif isinstance(value, dict):
        for item in value.values():
            found.extend(_collect_file_urls(item))
    elif isinstance(value, list):
        for item in value:
            found.extend(_collect_file_urls(item))
    return found


async def generate_kimodo_motion(
    prompt: str,
    *,
    duration_seconds: float,
    output_format: str,
) -> dict[str, Any]:
    config = motion_configuration_status()
    token = os.getenv("REPLICATE_API_TOKEN", "").strip()
    version = str(config["version"])
    if not config["configured"] or not token:
        raise MotionProviderNotConfigured("The FireMotion cloud motion provider is not configured")

    if output_format not in {"glb", "bvh"}:
        raise ValueError("Unsupported FireMotion output format")
    duration = min(10.0, max(1.0, float(duration_seconds)))
    if not prompt.strip() or len(prompt) > 1600:
        raise ValueError("Prompt must contain 1 to 1600 characters")
    blocked = blocked_motion_prompt_reason(prompt)
    if blocked:
        raise ValueError(blocked)

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Prefer": "wait=60",
        "Cancel-After": "10m",
    }
    # Keep one sample and a bounded duration to contain provider usage.
    request_body = {
        "version": version,
        "input": {
            "prompt": prompt.strip(),
            "duration": duration,
            "output_format": output_format,
            "preview": False,
            "skeleton_mesh": True,
            "postprocess": True,
        },
    }

    timeout = httpx.Timeout(connect=20.0, read=90.0, write=30.0, pool=20.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        try:
            created = await client.post(f"{REPLICATE_API}/predictions", headers=headers, json=request_body)
        except httpx.HTTPError as exc:
            raise MotionProviderError("Could not reach the hosted motion provider") from exc

        if not created.is_success:
            raise MotionProviderError("The hosted motion model rejected the request")
        try:
            prediction = created.json()
        except ValueError as exc:
            raise MotionProviderError("The hosted motion provider returned invalid JSON") from exc

        status = prediction.get("status")
        get_url = (prediction.get("urls") or {}).get("get")
        if status not in {"succeeded", "successful"}:
            if not isinstance(get_url, str) or not _safe_api_url(get_url):
                raise MotionProviderError("The hosted motion provider did not return a valid job URL")
            for _ in range(270):
                if status in {"failed", "canceled"}:
                    raise MotionProviderError("The hosted motion model could not finish this animation")
                await asyncio.sleep(2)
                try:
                    polled = await client.get(get_url, headers={"Authorization": f"Bearer {token}"})
                except httpx.HTTPError as exc:
                    raise MotionProviderError("Could not check the hosted motion job") from exc
                if not polled.is_success:
                    raise MotionProviderError("The hosted motion job status could not be read")
                try:
                    prediction = polled.json()
                except ValueError as exc:
                    raise MotionProviderError("The hosted motion provider returned invalid job data") from exc
                status = prediction.get("status")
                if status in {"succeeded", "successful"}:
                    break
            else:
                raise MotionProviderError("The hosted motion job exceeded its time limit")

        if status not in {"succeeded", "successful"}:
            raise MotionProviderError("The hosted motion model did not complete successfully")

        urls = _collect_file_urls(prediction.get("output"))
        allowed_url = None
        desired_suffix = f".{output_format}"
        for candidate in urls:
            parsed = urlparse(candidate)
            host = (parsed.hostname or "").lower()
            if (
                parsed.scheme == "https"
                and (host == "replicate.delivery" or host.endswith(".replicate.delivery"))
                and parsed.path.lower().endswith(desired_suffix)
            ):
                allowed_url = candidate
                break
        if allowed_url is None:
            raise MotionProviderError(f"The model did not return a {output_format.upper()} file")

        try:
            output_response = await client.get(allowed_url)
        except httpx.HTTPError as exc:
            raise MotionProviderError("The generated animation file could not be downloaded") from exc
        if not output_response.is_success:
            raise MotionProviderError("The generated animation file is unavailable")
        content = output_response.content
        if not content or len(content) > MAX_MOTION_BYTES:
            raise MotionProviderError("The generated animation file is empty or too large")

        if output_format == "glb" and not content.startswith(b"glTF"):
            raise MotionProviderError("The model output was not a valid GLB file")
        if output_format == "bvh" and not content.lstrip().startswith(b"HIERARCHY"):
            raise MotionProviderError("The model output was not a valid BVH file")

        return {
            "bytes": content,
            "mime_type": "model/gltf-binary" if output_format == "glb" else "text/plain",
            "file_name": f"FireMotion-{prediction.get('id', 'motion')}.{output_format}",
            "format": output_format,
            "model": "sprited/kimodo",
            "prediction_id": prediction.get("id"),
        }
