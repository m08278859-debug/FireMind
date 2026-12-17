"""Automatic routing for the single FireMotion user-facing animation system.

FireMotion chooses a compatible backend engine. Paid engines are never selected
unless the server operator explicitly enables automatic paid routing.
"""
from __future__ import annotations

import os
from typing import Any

from media_generation import media_configuration_status
from motion_generation import motion_configuration_status


class FireMotionRouteUnavailable(RuntimeError):
    """No explicitly permitted backend engine can produce the requested format."""


def _paid_uthana_auto_allowed() -> bool:
    return (
        os.getenv("FIREMOTION_AUTO_USE_PAID", "0").strip() == "1"
        and motion_configuration_status()["uthana"]["configured"]
    )


def firemotion_catalog_status() -> dict[str, Any]:
    motion = motion_configuration_status()
    media = media_configuration_status()
    paid_uthana_auto = _paid_uthana_auto_allowed()

    outputs: list[str] = []
    if media["video"]["configured"]:
        outputs.append("mp4")
    if motion["kimodo"]["configured"]:
        outputs.extend(["glb", "bvh"])
    if paid_uthana_auto:
        outputs.extend(["glb", "fbx"])

    return {
        "configured": bool(outputs),
        "outputs": list(dict.fromkeys(outputs)),
        "engines": {
            "kimodo": {
                "configured": bool(motion["kimodo"]["configured"]),
                "auto_selectable": bool(motion["kimodo"]["configured"]),
                "paid_or_metered_provider": True,
            },
            "uthana": {
                "configured": bool(motion["uthana"]["configured"]),
                "auto_selectable": paid_uthana_auto,
                "paid_or_metered_provider": True,
            },
            "video_renderer": {
                "configured": bool(media["video"]["configured"]),
                "auto_selectable": bool(media["video"]["configured"]),
                "paid_or_metered_provider": True,
            },
        },
        "paid_auto_routing": paid_uthana_auto,
    }


def resolve_firemotion_engine(output_format: str, duration_seconds: float = 4.0) -> str:
    """Resolve FireMotion's internal engine from the requested deliverable."""
    if not isinstance(output_format, str):
        raise ValueError("Output format must be a string")
    output_format = output_format.strip().lower()
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError) as exc:
        raise ValueError("Duration must be a number") from exc
    if not 0.2 <= duration <= 30.0:
        raise ValueError("Duration must be between 0.2 and 30 seconds")
    status = firemotion_catalog_status()

    if output_format == "mp4":
        if status["engines"]["video_renderer"]["auto_selectable"]:
            return "wan-video"
        raise FireMotionRouteUnavailable("The FireMotion video renderer is not configured")

    if output_format == "bvh":
        if status["engines"]["kimodo"]["auto_selectable"]:
            return "kimodo-3d"
        raise FireMotionRouteUnavailable("The FireMotion BVH engine is not configured")

    if output_format == "fbx":
        if duration > 9.0:
            raise FireMotionRouteUnavailable("The Uthana FBX engine supports clips up to 9 seconds")
        if status["engines"]["uthana"]["auto_selectable"]:
            return "uthana-3d"
        raise FireMotionRouteUnavailable(
            "FBX export requires the paid Uthana engine and explicit server-operator approval"
        )

    if output_format == "glb":
        # Uthana is preferred only after explicit paid auto-routing approval
        # and only when the requested clip fits its 9-second limit.
        if status["engines"]["uthana"]["auto_selectable"] and duration <= 9.0:
            return "uthana-3d"
        if status["engines"]["kimodo"]["auto_selectable"]:
            return "kimodo-3d"
        if status["engines"]["uthana"]["auto_selectable"]:
            raise FireMotionRouteUnavailable("Uthana supports clips up to 9 seconds; shorten the requested duration")
        raise FireMotionRouteUnavailable("No approved 3D motion engine is configured")

    raise ValueError("FireMotion supports GLB, BVH, FBX (paid opt-in), or MP4 output")
