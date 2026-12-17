"""Paid hosted motion-model adapters were removed.

FireMotion now routes to firemotion_local.py (self-hosted Blender) and does not
call Replicate, Hugging Face Inference Providers, or any metered generation API.
"""
from __future__ import annotations
from typing import Any


class MotionProviderNotConfigured(RuntimeError):
    pass


class MotionProviderError(RuntimeError):
    pass


def motion_configuration_status() -> dict[str, Any]:
    return {
        "kimodo": {"configured": False, "paid": False, "retired": True},
        "uthana": {"configured": False, "paid": False, "retired": True},
    }


def blocked_motion_prompt_reason(prompt: str) -> str | None:
    # The complete prompt is checked by the shared generation policy and the
    # local renderer's allowlisted scene planner.
    return None
