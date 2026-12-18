"""Server-side SprongMotion CPU inference for FireMotion.

The APK never receives model weights. A pinned, SHA-256-verified GGUF file is
downloaded once into the persistent server data volume and used by a small C
runner built from the Apache-2.0 SprongMotion runtime. Only fixed action
prompts selected from the validated storyboard are sent to the model.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Any

import httpx

LOGGER = logging.getLogger(__name__)

MODEL_FILENAME = "SprongMotion-14M-v1.0-Q8_0.gguf"
MODEL_SIZE_BYTES = 33_337_824
MODEL_SHA256 = "68fbd311a0d7d75f60508b35254171583c85880e7e124140457b57ac84c5de9d"
MODEL_REVISION = "f1c84bf"
MODEL_URL = (
    "https://huggingface.co/SegerEnd/SprongMotion-14M/resolve/"
    f"{MODEL_REVISION}/{MODEL_FILENAME}"
)
MODEL_LICENSE = "Apache-2.0"
RUNTIME_VERSION = "1.1.0"
_DOWNLOAD_LOCK = threading.Lock()

# These prompts are authored and bounded by FireMind. Raw user screenplay text
# is never passed to the native model or interpreted as a shell command.
_ACTION_PROMPTS: dict[str, str] = {
    "walk": "a person walks forward at a natural pace",
    "run": "a person runs forward with energetic arm swings",
    "jump": "a person jumps up and lands",
    "wave": "a person waves with the right hand",
    "dance": "a person dances energetically",
    "turn": "a person turns around",
    "clap": "a person claps both hands",
    "point": "a person points forward with the right hand",
    "react": "a person reacts with surprise",
    "look": "a person looks around",
    "sneak": "a person crouch-walks forward carefully",
    "sit": "a person sits down",
    "hide": "a person crouches down and stays low",
    "climb": "a person steps up onto a low platform",
    "fall": "a person stumbles forward and catches balance",
    "nod": "a person nods while speaking",
    "present": "a person gestures while presenting",
    "open": "a person reaches forward as if opening a door",
    "collect": "a person bends down and picks up an object",
    "activate": "a person reaches forward and presses a button",
    "inspect": "a person leans forward to inspect an object",
}


class SprongMotionUnavailable(RuntimeError):
    """The optional CPU motion model is not ready on this server."""


def _model_directory() -> Path:
    return Path(os.getenv("FIREMIND_MODEL_DIR", "/data/firemotion/models")).expanduser()


def _runner_path() -> str | None:
    configured = os.getenv("FIREMIND_SPRONGMOTION_BIN", "").strip()
    if configured:
        found = shutil.which(configured) or (configured if Path(configured).is_file() else None)
        return str(Path(found).resolve()) if found else None
    return shutil.which("sprongmotion-runner")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_valid_model(path: Path) -> bool:
    try:
        return (
            path.is_file()
            and path.stat().st_size == MODEL_SIZE_BYTES
            and _sha256_file(path) == MODEL_SHA256
        )
    except OSError:
        return False


def ensure_model_downloaded() -> Path:
    """Download only the pinned public model into server storage; verify size and hash."""
    directory = _model_directory()
    destination = directory / MODEL_FILENAME
    with _DOWNLOAD_LOCK:
        if _is_valid_model(destination):
            return destination
        directory.mkdir(parents=True, exist_ok=True)
        if destination.exists():
            destination.unlink()
        partial = directory / (MODEL_FILENAME + f".{os.getpid()}.part")
        partial.unlink(missing_ok=True)
        total = 0
        try:
            timeout = httpx.Timeout(connect=25.0, read=90.0, write=25.0, pool=25.0)
            with httpx.Client(timeout=timeout, follow_redirects=True) as client:
                with client.stream(
                    "GET",
                    MODEL_URL,
                    headers={"User-Agent": "FireMind/FireMotion model-cache"},
                ) as response:
                    response.raise_for_status()
                    declared_size = response.headers.get("content-length")
                    if declared_size:
                        try:
                            if int(declared_size) != MODEL_SIZE_BYTES:
                                raise SprongMotionUnavailable("Unexpected model download size")
                        except ValueError as exc:
                            raise SprongMotionUnavailable("Invalid model download length") from exc
                    with partial.open("wb") as handle:
                        for chunk in response.iter_bytes(256 * 1024):
                            if not chunk:
                                continue
                            total += len(chunk)
                            if total > MODEL_SIZE_BYTES:
                                raise SprongMotionUnavailable("Model download exceeded its fixed size limit")
                            handle.write(chunk)
                        handle.flush()
                        os.fsync(handle.fileno())
            if total != MODEL_SIZE_BYTES or _sha256_file(partial) != MODEL_SHA256:
                raise SprongMotionUnavailable("Downloaded motion model failed integrity verification")
            os.replace(partial, destination)
            try:
                destination.chmod(0o640)
            except OSError:
                pass
            return destination
        except (httpx.HTTPError, OSError, SprongMotionUnavailable):
            partial.unlink(missing_ok=True)
            raise


def model_status() -> dict[str, Any]:
    runner = _runner_path()
    cached = _is_valid_model(_model_directory() / MODEL_FILENAME)
    return {
        "name": "SprongMotion-14M",
        "engine": "CPU text-to-motion",
        "license": MODEL_LICENSE,
        "runtime_version": RUNTIME_VERSION,
        "runner_available": bool(runner),
        "model_cached_on_server": cached,
        "model_downloads_to_phone": False,
        "model_download_on_first_use": bool(runner and not cached),
        "supported_actions": sorted(_ACTION_PROMPTS),
        "notes": (
            "English motion prompts are generated from FireMind's fixed action allowlist. "
            "The 22-joint model does not animate fingers or object contact; clips are generated "
            "in blocks of 0.5–10 seconds and retargeted in Blender."
        ),
    }


def prepare_motion_bvh(plan: dict[str, Any], workdir: Path) -> dict[str, Any] | None:
    """Return a verified BVH timeline for Blender, or None to use procedural fallback."""
    runner = _runner_path()
    if not runner:
        return None

    shots = plan.get("shots")
    if not isinstance(shots, list) or not shots or len(shots) > 32:
        return None

    blocks: list[tuple[float, int, str]] = []
    total_model_seconds = 0.0
    base_seed = int(plan.get("story_seed", 0)) & 0x7FFFFFFF
    for index, shot in enumerate(shots):
        if not isinstance(shot, dict):
            return None
        action = shot.get("action")
        prompt = _ACTION_PROMPTS.get(action)
        if not prompt:
            return None
        try:
            requested = float(shot.get("duration_seconds", 0.0))
        except (TypeError, ValueError):
            return None
        if not 0.0 < requested <= 60.0:
            return None
        # The model accepts 0.5–10 second clips. Blender retimes each generated
        # block to its storyboard beat, so short/long shots keep the edit timing.
        model_seconds = max(0.5, min(10.0, requested))
        total_model_seconds += model_seconds
        seed = (base_seed + index * 7919) & 0x7FFFFFFF
        blocks.append((model_seconds, seed, prompt))

    if total_model_seconds > 600.0:
        return None

    try:
        model_path = ensure_model_downloaded()
        workdir.mkdir(parents=True, exist_ok=True)
        bvh_path = workdir / "sprongmotion_timeline.bvh"
        metadata_path = workdir / "sprongmotion_timeline.json"
        lines = [
            f"{seconds:.3f}\t{seed}\t{prompt}"
            for seconds, seed, prompt in blocks
        ]
        cpu_count = os.cpu_count() or 2
        default_threads = max(1, min(4, cpu_count))
        try:
            threads = int(os.getenv("FIREMIND_SPRONGMOTION_THREADS", str(default_threads)))
        except ValueError:
            threads = default_threads
        threads = max(1, min(8, threads))
        safe_env = {
            "PATH": os.getenv("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": os.getenv("HOME", "/tmp"),
            "LANG": "C.UTF-8",
            "OMP_NUM_THREADS": str(threads),
        }
        timeout_seconds = max(45, min(600, int(total_model_seconds * 4 + 30)))
        result = subprocess.run(
            [runner, str(model_path), str(bvh_path), str(metadata_path), str(threads)],
            input="\n".join(lines) + "\n",
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout_seconds,
            check=False,
            env=safe_env,
        )
        if result.returncode != 0:
            raise SprongMotionUnavailable("The CPU motion model could not generate a valid timeline")
        if not bvh_path.is_file() or not metadata_path.is_file():
            raise SprongMotionUnavailable("The CPU motion model did not return a complete BVH timeline")
        if bvh_path.stat().st_size < 256 or bvh_path.stat().st_size > 64 * 1024 * 1024:
            raise SprongMotionUnavailable("The generated BVH file is outside the permitted size range")
        # A BVH contains a hierarchy section for every joint before the MOTION
        # marker. The complete header can easily exceed 256 bytes for 22 joints.
        with bvh_path.open("r", encoding="utf-8", errors="strict") as handle:
            header = handle.read(64 * 1024)
        if not header.lstrip().startswith("HIERARCHY") or "\nMOTION" not in header:
            raise SprongMotionUnavailable("The generated motion file is not a valid BVH")
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        starts = metadata.get("block_start_frames")
        frame_count = metadata.get("frame_count")
        if (
            metadata.get("fps") != 20
            or metadata.get("block_count") != len(blocks)
            or not isinstance(starts, list)
            or len(starts) != len(blocks) + 1
            or not isinstance(frame_count, int)
            or frame_count < 1
            or starts[0] != 0
            or starts[-1] != frame_count
            or any(not isinstance(value, int) for value in starts)
            or any(right <= left for left, right in zip(starts, starts[1:]))
        ):
            raise SprongMotionUnavailable("The generated motion timeline metadata is invalid")
        return {
            "bvh_path": str(bvh_path),
            "fps": 20,
            "frame_count": frame_count,
            "block_start_frames": starts,
            "block_count": len(blocks),
            "engine": "SprongMotion-14M",
        }
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError,
            subprocess.SubprocessError, httpx.HTTPError, SprongMotionUnavailable) as exc:
        LOGGER.warning("SprongMotion is unavailable for this render; procedural motion will be used: %s", exc)
        return None
