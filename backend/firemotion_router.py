"""Single free FireMotion entry backed by the self-hosted Blender renderer."""
from __future__ import annotations

from typing import Any

from firemotion_local import renderer_status, RENDER_SECONDS_MIN, RENDER_SECONDS_MAX


class FireMotionRouteUnavailable(RuntimeError):
    pass


def firemotion_catalog_status() -> dict[str, Any]:
    status = renderer_status()
    return {
        "configured": status["configured"],
        "outputs": status["formats"] if status["configured"] else [],
        "engines": {
            "blender_local": {
                "configured": status["configured"],
                "auto_selectable": status["configured"],
                "paid_or_metered_provider": False,
            }
        },
        "paid_auto_routing": False,
        "provider_tokens_required": False,
        "external_inference": False,
        "description": status.get("note", "Self-hosted Blender renderer"),
    }


def resolve_firemotion_engine(output_format: str, duration_seconds: float = 4.0) -> str:
    status = firemotion_catalog_status()
    if output_format not in {"mp4", "project-zip"}:
        raise ValueError("FireMotion now supports MP4 video or an editable Blender project ZIP")
    if not status["configured"]:
        raise FireMotionRouteUnavailable(
            "Install Blender and ffprobe on the FireMind server to enable free local rendering"
        )
    if not RENDER_SECONDS_MIN <= float(duration_seconds) <= RENDER_SECONDS_MAX:
        raise ValueError("FireMotion duration must be between 2 seconds and 1 hour")
    return "blender-local"
