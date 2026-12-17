"""Safe director-style prompt shaping for FireMotion creator workflows.

This improves prompt structure, but it does not create missing assets, render scenes,
or guarantee professional output. The resulting prompt is screened again by the
shared safety pipeline before any provider can be called.
"""
from __future__ import annotations


def build_firemotion_prompt(user_prompt: str, output_format: str) -> str:
    prompt = user_prompt.strip()
    if not prompt or len(prompt) > 1600:
        raise ValueError("Prompt must contain 1 to 1600 characters")

    output_format = output_format.strip().lower()
    if output_format == "mp4":
        direction = (
            "keep one clear visual subject, deliberate framing, coherent lighting, "
            "stable camera movement, smooth temporal continuity, consistent character "
            "and environment details, readable action, clean transitions, and a polished "
            "short-form creator-video composition"
        )
    elif output_format in {"glb", "bvh", "fbx"}:
        direction = (
            "use a readable starting pose, clear key poses, natural timing, smooth "
            "acceleration and deceleration, balanced weight shifts, stable foot contact "
            "where applicable, consistent motion, and a clean settled ending pose"
        )
    else:
        raise ValueError("Unsupported FireMotion output format")

    # Remove only trailing sentence punctuation so the director note does not
    # become an accidental extra Kimodo action segment.
    base = prompt.rstrip().rstrip(".!?").strip()
    if not base:
        raise ValueError("Describe at least one animation action")
    return f"{base}; {direction}"
