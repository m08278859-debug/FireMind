"""Cloud text-to-motion adapter for FireMotion.

The Replicate token is server-only. No model weights are downloaded to Android.
The pinned model version is an unofficial community deployment of NVIDIA Kimodo.
"""
from __future__ import annotations

import asyncio
import os
import re
from urllib.parse import urlparse
from typing import Any

import httpx

from safety_pipeline import inspect_generation_prompt, visual_output_review_available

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
    uthana_enabled = os.getenv("FIREMOTION_UTHANA_ENABLED", "0").strip() == "1"
    return {
        "kimodo": {
            "configured": token_ready and bool(version),
            "provider": "Replicate",
            "model": "sprited/kimodo",
            "version": version,
            "formats": ["glb", "bvh"],
            "note": (
                "Community-hosted Kimodo 3D skeletal motion. GLB/BVH output; "
                "generated motion needs retargeting and animator review."
            ),
        },
        "uthana": {
            "configured": token_ready and uthana_enabled,
            "provider": "Replicate",
            "model": "uthana/text-to-motion-diffusion-v2",
            "formats": ["glb", "fbx"],
            "paid": True,
            "enabled_by_operator": uthana_enabled,
            "note": (
                "Official Uthana diffusion text-to-motion model. Rigged biped animation; "
                "no facial animation or scene physics."
            ),
        },
    }


def split_motion_segments(prompt: str) -> list[str]:
    """Split Kimodo's period-delimited sequential-action prompt into segments."""
    segments = [
        item.strip().strip(" ;")
        for item in re.split(r"(?<=[.!?])\\s+", prompt.strip())
        if item.strip().strip(" ;")
    ]
    if not segments or len(segments) > 10:
        raise ValueError("Use between 1 and 10 clear action segments")
    return segments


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
    config = motion_configuration_status()["kimodo"]
    token = os.getenv("REPLICATE_API_TOKEN", "").strip()
    version = str(config["version"])
    if not config["configured"] or not token:
        raise MotionProviderNotConfigured("The FireMotion cloud motion provider is not configured")

    if output_format not in {"glb", "bvh"}:
        raise ValueError("Unsupported FireMotion output format")
    duration = min(10.0, max(1.0, float(duration_seconds)))
    if not prompt.strip() or len(prompt) > 2400:
        raise ValueError("Prompt must contain 1 to 1600 characters")
    policy = inspect_generation_prompt(prompt, "animation")
    if policy.blocked:
        raise ValueError(policy.reply)
    blocked = blocked_motion_prompt_reason(prompt)
    if blocked:
        raise ValueError(blocked)
    if not visual_output_review_available():
        raise MotionProviderNotConfigured("Generated animation is disabled until independent visual safety review is implemented")

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Prefer": "wait=60",
        "Cancel-After": "10m",
    }
    # Kimodo treats full stops as sequential motion-segment separators.
    # Split the requested total runtime evenly so multi-action prompts do not
    # accidentally multiply the user's selected clip duration.
    segments = split_motion_segments(prompt)
    per_segment_duration = duration / len(segments)
    if per_segment_duration < 0.5:
        raise ValueError("The selected duration is too short for the number of action segments")
    request_input = {
        "prompt": prompt.strip(),
        "model": "Kimodo-SOMA-RP-v1.1",
        "duration": round(per_segment_duration, 2),
        "diffusion_steps": 100,
        "output_format": output_format,
        "preview": False,
        # Export joint animation only; avoid the model's bone-and-joint stand-in
        # so a real character rig can be retargeted in Blender.
        "skeleton_mesh": False,
        "postprocess": True,
    }
    if len(segments) > 1:
        request_input["segment_durations"] = [
            round(per_segment_duration, 2) for _ in segments
        ]
    request_body = {"version": version, "input": request_input}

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

async def generate_uthana_motion(
    prompt: str,
    *,
    duration_seconds: float,
    output_format: str,
) -> dict[str, Any]:
    """Run the optional paid Uthana diffusion motion model in the cloud."""
    config = motion_configuration_status()["uthana"]
    token = os.getenv("REPLICATE_API_TOKEN", "").strip()
    if not config["configured"] or not token:
        raise MotionProviderNotConfigured(
            "The optional paid Uthana model is not enabled by the server operator"
        )
    if output_format not in {"glb", "fbx"}:
        raise ValueError("Uthana output must be GLB or FBX")
    duration = min(9.0, max(0.2, float(duration_seconds)))
    if not prompt.strip() or len(prompt) > 2400:
        raise ValueError("Prompt must contain 1 to 1600 characters")
    policy = inspect_generation_prompt(prompt, "animation")
    if policy.blocked:
        raise ValueError(policy.reply)
    blocked = blocked_motion_prompt_reason(prompt)
    if blocked:
        raise ValueError(blocked)
    if not visual_output_review_available():
        raise MotionProviderNotConfigured("Generated animation is disabled until independent visual safety review is implemented")

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Prefer": "wait=60",
        "Cancel-After": "10m",
    }
    request_body = {
        "input": {
            "prompt": prompt.strip(),
            "character": "Tar",
            "output_ext": output_format.upper(),
            "fps": 24,
            "seed": 0,
            "foot_ik": True,
            "no_mesh": False,
            "internal_ik": True,
            "motion_length": duration,
            "cfg_scale": 1.0,
        },
    }
    timeout = httpx.Timeout(connect=20.0, read=90.0, write=30.0, pool=20.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        try:
            created = await client.post(
                f"{REPLICATE_API}/models/uthana/text-to-motion-diffusion-v2/predictions",
                headers=headers,
                json=request_body,
            )
        except httpx.HTTPError as exc:
            raise MotionProviderError("Could not reach the hosted Uthana motion model") from exc
        if not created.is_success:
            raise MotionProviderError("The hosted Uthana model rejected the request")
        try:
            prediction = created.json()
        except ValueError as exc:
            raise MotionProviderError("The Uthana provider returned invalid JSON") from exc

        status = prediction.get("status")
        get_url = (prediction.get("urls") or {}).get("get")
        if status not in {"succeeded", "successful"}:
            if not isinstance(get_url, str) or not _safe_api_url(get_url):
                raise MotionProviderError("The Uthana provider did not return a valid prediction URL")
            for _ in range(270):
                if status in {"failed", "canceled"}:
                    raise MotionProviderError("The Uthana model could not finish this animation")
                await asyncio.sleep(2)
                try:
                    polled = await client.get(
                        get_url,
                        headers={"Authorization": f"Bearer {token}"},
                    )
                except httpx.HTTPError as exc:
                    raise MotionProviderError("Could not check the Uthana motion job") from exc
                if not polled.is_success:
                    raise MotionProviderError("The Uthana job status could not be read")
                try:
                    prediction = polled.json()
                except ValueError as exc:
                    raise MotionProviderError("The Uthana provider returned invalid job data") from exc
                status = prediction.get("status")
                if status in {"succeeded", "successful"}:
                    break
            else:
                raise MotionProviderError("The Uthana job exceeded its time limit")

        if status not in {"succeeded", "successful"}:
            raise MotionProviderError("The Uthana model did not complete successfully")

        urls = _collect_file_urls(prediction.get("output"))
        suffix = f".{output_format}"
        result_url = next(
            (
                candidate for candidate in urls
                if urlparse(candidate).scheme == "https"
                and (
                    (urlparse(candidate).hostname or "").lower() == "replicate.delivery"
                    or (urlparse(candidate).hostname or "").lower().endswith(".replicate.delivery")
                )
                and urlparse(candidate).path.lower().endswith(suffix)
            ),
            None,
        )
        if result_url is None:
            raise MotionProviderError(f"The Uthana model did not return a {output_format.upper()} file")
        try:
            output_response = await client.get(result_url)
        except httpx.HTTPError as exc:
            raise MotionProviderError("The Uthana animation file could not be downloaded") from exc
        if not output_response.is_success:
            raise MotionProviderError("The Uthana animation file is unavailable")
        result_bytes = output_response.content
        if not result_bytes or len(result_bytes) > MAX_MOTION_BYTES:
            raise MotionProviderError("The Uthana animation file is empty or too large")
        if output_format == "glb" and not result_bytes.startswith(b"glTF"):
            raise MotionProviderError("The Uthana output was not a valid GLB file")
        if output_format == "fbx" and not (
            result_bytes.startswith(b"Kaydara FBX Binary")
            or result_bytes.lstrip().startswith(b"; FBX")
        ):
            raise MotionProviderError("The Uthana output was not a valid FBX file")

        return {
            "bytes": result_bytes,
            "mime_type": "model/gltf-binary" if output_format == "glb" else "application/octet-stream",
            "file_name": f"FireMotion-Uthana-{prediction.get('id', 'motion')}.{output_format}",
            "format": output_format,
            "model": "uthana/text-to-motion-diffusion-v2",
            "prediction_id": prediction.get("id"),
        }
