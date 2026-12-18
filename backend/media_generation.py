"""Paid hosted media providers have been removed from FireMind.

Image and standalone video generation remain disabled rather than silently
calling a metered provider. FireMotion uses its own self-hosted Blender engine.
"""
from __future__ import annotations

from typing import Any
from safety_pipeline import inspect_generation_prompt


class MediaProviderNotConfigured(RuntimeError):
    pass


def media_configuration_status() -> dict[str, dict[str, Any]]:
    return {
        "image": {"configured": False, "model": "none", "provider": "none", "paid": False},
        "video": {"configured": False, "model": "none", "provider": "none", "paid": False},
    }


def blocked_media_prompt_reason(prompt: str) -> str | None:
    decision = inspect_generation_prompt(prompt, "image")
    return decision.reply if decision.blocked else None


def generate_image(prompt: str) -> bytes:
    raise MediaProviderNotConfigured("Standalone image generation is not connected; no paid provider is used")


def generate_video(prompt: str) -> bytes:
    raise MediaProviderNotConfigured("Standalone video generation was removed; use the free FireMotion scene renderer")
