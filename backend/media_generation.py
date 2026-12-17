"""Server-side image/video generation through Hugging Face Inference Providers."""
from __future__ import annotations

import io
import os
import re

from safety_pipeline import inspect_generation_prompt, visual_output_review_available

DEFAULT_IMAGE_MODEL = "black-forest-labs/FLUX.1-schnell"
DEFAULT_VIDEO_MODEL = "Wan-AI/Wan2.2-TI2V-5B"
DEFAULT_PROVIDER = "fal-ai"


class MediaProviderNotConfigured(RuntimeError):
    pass


_MEDIA_BLOCK_PATTERNS = (
    re.compile(r"\b(?:porn(?:ographic)?|nude|nudity|erotic|explicit\s+sex|sex\s+scene)\b", re.I),
    re.compile(r"\b(?:sexual(?:ized|ise|ize)?\s+(?:minor|child|teen)|minor\s+sexual)\b", re.I),
    re.compile(r"\b(?:graphic\s+gore|gore|dismember(?:ment)?|exposed\s+organs|extreme\s+blood)\b", re.I),
    re.compile(r"\bdeepfake\b", re.I),
    re.compile(r"\b(?:firearm|gun|rifle|pistol|weapon|explosive|bomb|knife)\b", re.I),
)


def media_configuration_status() -> dict[str, dict[str, str | bool]]:
    token_ready = bool(os.getenv("HF_TOKEN", "").strip())
    image_model = os.getenv("HF_IMAGE_MODEL", DEFAULT_IMAGE_MODEL).strip()
    image_provider = os.getenv("HF_IMAGE_PROVIDER", DEFAULT_PROVIDER).strip()
    video_model = os.getenv("HF_VIDEO_MODEL", DEFAULT_VIDEO_MODEL).strip()
    video_provider = os.getenv("HF_VIDEO_PROVIDER", DEFAULT_PROVIDER).strip()
    return {
        "image": {"configured": token_ready and bool(image_model) and bool(image_provider),
                  "model": image_model, "provider": image_provider},
        "video": {"configured": token_ready and bool(video_model) and bool(video_provider),
                  "model": video_model, "provider": video_provider},
    }


def blocked_media_prompt_reason(prompt: str) -> str | None:
    policy = inspect_generation_prompt(prompt, "image")
    if policy.blocked:
        return policy.reply
    normalized = " ".join(prompt.split())
    if any(pattern.search(normalized) for pattern in _MEDIA_BLOCK_PATTERNS):
        return "This prompt is not allowed by FireMind media safety rules."
    return None


def _client(provider: str):
    token = os.getenv("HF_TOKEN", "").strip()
    if not token:
        raise MediaProviderNotConfigured("HF_TOKEN is missing")
    try:
        from huggingface_hub import InferenceClient
    except ImportError as exc:
        raise MediaProviderNotConfigured("huggingface_hub is not installed") from exc
    return InferenceClient(provider=provider, api_key=token)


def generate_image(prompt: str) -> bytes:
    policy = inspect_generation_prompt(prompt, "image")
    if policy.blocked:
        raise ValueError(policy.reply)
    if not visual_output_review_available():
        raise MediaProviderNotConfigured("Generated images are disabled until independent visual safety review is implemented")
    status = media_configuration_status()["image"]
    if not status["configured"]:
        raise MediaProviderNotConfigured("Image provider is not configured")
    client = _client(str(status["provider"]))
    image = client.text_to_image(prompt, model=str(status["model"]),
                                 width=768, height=768, num_inference_steps=4)
    output = io.BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def generate_video(prompt: str) -> bytes:
    policy = inspect_generation_prompt(prompt, "video")
    if policy.blocked:
        raise ValueError(policy.reply)
    if not visual_output_review_available():
        raise MediaProviderNotConfigured("Generated videos are disabled until independent visual safety review is implemented")
    status = media_configuration_status()["video"]
    if not status["configured"]:
        raise MediaProviderNotConfigured("Video provider is not configured")
    client = _client(str(status["provider"]))
    video = client.text_to_video(prompt, model=str(status["model"]),
                                 num_frames=49, num_inference_steps=20, guidance_scale=5.0)
    if isinstance(video, bytearray):
        video = bytes(video)
    if not isinstance(video, bytes):
        raise RuntimeError("The provider returned an unexpected video type")
    return video
