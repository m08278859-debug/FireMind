#!/usr/bin/env python3
"""FireMind volunteer P2P worker for official NVIDIA Kimodo.

The worker only runs a fixed, local Kimodo CLI command. It never evaluates
commands, scripts, or shell snippets received from the network.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

API_BASE = os.getenv("FIREMIND_API_URL", "").strip().rstrip("/")
ENROLLMENT_TOKEN = os.getenv("FIREMIND_P2P_ENROLLMENT_TOKEN", "").strip()
WORKER_TOKEN_FILE = Path(os.getenv(
    "FIREMIND_P2P_WORKER_TOKEN_FILE",
    str(Path.home() / ".firemind" / "worker.json"),
))
WORKER_NAME = os.getenv("FIREMIND_P2P_WORKER_NAME", platform.node() or "firemind-peer")[:64]
KIMODO_CLI = os.getenv("FIREMIND_KIMODO_CLI", "kimodo_gen").strip()
KIMODO_MODEL = "Kimodo-SOMA-RP-v1.2"
CAPABILITY = "kimodo-soma-rp-v1.2-bvh"
MAX_RESULT_BYTES = 24 * 1024 * 1024
JOB_TIMEOUT_SECONDS = 20 * 60


def validate_api_base(value: str) -> str:
    parsed = urlparse(value)
    local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if not (parsed.scheme == "https" or local_http):
        raise ValueError("FIREMIND_API_URL must use HTTPS (HTTP is allowed only for localhost tests)")
    if not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("FIREMIND_API_URL must be a plain origin URL")
    return value.rstrip("/")


def _headers(worker: dict[str, str]) -> dict[str, str]:
    return {
        "Authorization": "Bearer " + worker["worker_token"],
        "X-FireMind-Worker-ID": worker["worker_id"],
    }


def _save_worker(worker: dict[str, str]) -> None:
    WORKER_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = WORKER_TOKEN_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(worker), encoding="utf-8")
    try:
        temporary.chmod(0o600)
    except OSError:
        pass
    temporary.replace(WORKER_TOKEN_FILE)
    try:
        WORKER_TOKEN_FILE.chmod(0o600)
    except OSError:
        pass


def _load_worker() -> dict[str, str] | None:
    try:
        value = json.loads(WORKER_TOKEN_FILE.read_text(encoding="utf-8"))
        if (
            isinstance(value, dict)
            and isinstance(value.get("worker_id"), str)
            and isinstance(value.get("worker_token"), str)
        ):
            return {"worker_id": value["worker_id"], "worker_token": value["worker_token"]}
    except (OSError, ValueError, TypeError):
        return None
    return None


def register_worker(client: httpx.Client) -> dict[str, str]:
    if len(ENROLLMENT_TOKEN) < 32:
        raise RuntimeError("Set the one-time FIREMIND_P2P_ENROLLMENT_TOKEN provided by the server operator.")
    response = client.post(
        API_BASE + "/v1/p2p/workers/register",
        headers={"Authorization": "Bearer " + ENROLLMENT_TOKEN},
        json={
            "worker_name": WORKER_NAME,
            "capabilities": [CAPABILITY],
        },
    )
    if response.status_code >= 400:
        raise RuntimeError("P2P enrollment failed. Check the server URL, enrollment token, and server-side P2P switch.")
    data = response.json()
    worker = {
        "worker_id": data["worker_id"],
        "worker_token": data["worker_token"],
    }
    _save_worker(worker)
    print("Registered as FireMind P2P worker:", worker["worker_id"])
    print("The worker token was saved locally with restricted file permissions.")
    return worker


def heartbeat(client: httpx.Client, worker: dict[str, str], active_job_id: str | None = None) -> None:
    body = {"active_job_id": active_job_id} if active_job_id else {}
    response = client.post(
        f"{API_BASE}/v1/p2p/workers/{worker['worker_id']}/heartbeat",
        headers=_headers(worker),
        json=body,
    )
    if response.status_code == 401:
        raise RuntimeError("Worker token was revoked. Ask the server operator to re-enroll this node.")
    response.raise_for_status()


def _model_environment() -> dict[str, str]:
    # Use an allowlist rather than inheriting the coordinator client's whole
    # environment. No API/provider credentials are passed into model code.
    allowed = (
        "PATH",
        "HOME",
        "TMPDIR",
        "TEMP",
        "TMP",
        "LANG",
        "LC_ALL",
        "CUDA_VISIBLE_DEVICES",
        "CUDA_HOME",
        "LD_LIBRARY_PATH",
        "NVIDIA_VISIBLE_DEVICES",
        "NVIDIA_DRIVER_CAPABILITIES",
        "HF_HOME",
        "HUGGINGFACE_HUB_CACHE",
        "TRANSFORMERS_CACHE",
    )
    environment = {key: os.environ[key] for key in allowed if os.environ.get(key)}
    environment["TEXT_ENCODER_DEVICE"] = os.getenv("TEXT_ENCODER_DEVICE", "cpu")
    return environment


def resolve_kimodo_cli() -> str:
    cli = shutil.which(KIMODO_CLI) if not Path(KIMODO_CLI).is_file() else KIMODO_CLI
    if not cli:
        raise RuntimeError(
            "kimodo_gen was not found. Install the official NVIDIA Kimodo environment before joining the mesh."
        )
    try:
        completed = subprocess.run(
            [cli, "--help"],
            cwd=None,
            env=_model_environment(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=60,
            check=False,
            shell=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError("The local Kimodo CLI could not be started safely.") from exc
    if completed.returncode != 0:
        raise RuntimeError("The local Kimodo CLI health check failed. Fix the worker installation before registering.")
    return str(Path(cli).resolve())


def _run_kimodo(prompt: str, duration: float) -> bytes:
    if not prompt or len(prompt) > 1600 or prompt.lstrip().startswith("-"):
        raise ValueError("Prompt length or first argument is invalid.")
    if not 1.0 <= duration <= 10.0:
        raise ValueError("Motion duration is outside the supported range.")

    cli = resolve_kimodo_cli()

    with tempfile.TemporaryDirectory(prefix="firemind-kimodo-") as workdir:
        output_stem = Path(workdir) / "firemotion"
        args = [
            cli,
            prompt,
            "--model", KIMODO_MODEL,
            "--duration", f"{duration:.2f}",
            "--diffusion_steps", "150",
            "--num_samples", "1",
            "--output", str(output_stem),
            "--bvh",
            "--bvh_standard_tpose",
        ]
        environment = _model_environment()
        completed = subprocess.run(
            args,
            cwd=workdir,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=JOB_TIMEOUT_SECONDS,
            check=False,
            shell=False,
        )
        if completed.returncode != 0:
            stderr = completed.stderr.decode("utf-8", errors="replace")[-800:]
            raise RuntimeError("Kimodo failed on this worker: " + stderr.strip()[-600:])

        output_file = Path(str(output_stem) + ".bvh")
        if not output_file.is_file():
            raise RuntimeError("Kimodo finished but did not produce the requested BVH file.")
        if output_file.stat().st_size <= 0 or output_file.stat().st_size > MAX_RESULT_BYTES:
            raise RuntimeError("Kimodo returned an empty or oversized BVH file.")
        raw = output_file.read_bytes()
        if not raw.lstrip().startswith(b"HIERARCHY") or b"MOTION" not in raw[:200_000]:
            raise RuntimeError("Kimodo returned an invalid BVH file.")
        return raw


def _keep_lease_alive(client: httpx.Client, worker: dict[str, str], job_id: str, stop: threading.Event) -> None:
    while not stop.wait(20):
        try:
            heartbeat(client, worker, job_id)
        except Exception as exc:
            print("Worker heartbeat warning:", str(exc)[:180], file=sys.stderr)


def process_job(client: httpx.Client, worker: dict[str, str], job: dict[str, Any]) -> None:
    job_id = job.get("job_id")
    payload = job.get("payload")
    if not isinstance(job_id, str) or not isinstance(payload, dict):
        raise ValueError("The coordinator returned a malformed job.")
    if job.get("model") != "kimodo-3d" or job.get("output_format") != "bvh":
        raise ValueError("This worker only accepts Kimodo BVH tasks.")

    prompt = payload.get("prompt")
    duration = float(payload.get("duration_seconds", 4.0))
    stop = threading.Event()
    keepalive = threading.Thread(
        target=_keep_lease_alive,
        args=(client, worker, job_id, stop),
        daemon=True,
    )
    keepalive.start()
    try:
        print("Processing FireMotion P2P task:", job_id)
        raw = _run_kimodo(prompt, duration)
        result_b64 = base64.b64encode(raw).decode("ascii")
        response = client.post(
            f"{API_BASE}/v1/p2p/workers/{worker['worker_id']}/jobs/{job_id}/complete",
            headers=_headers(worker),
            json={"result_base64": result_b64},
        )
        response.raise_for_status()
        print("Completed task:", job_id, "bytes:", len(raw))
    except Exception as exc:
        try:
            client.post(
                f"{API_BASE}/v1/p2p/workers/{worker['worker_id']}/jobs/{job_id}/fail",
                headers=_headers(worker),
                json={"error": str(exc)[:160]},
            )
        except Exception:
            pass
        raise
    finally:
        stop.set()
        keepalive.join(timeout=3)
        heartbeat(client, worker)


def main() -> int:
    parser = argparse.ArgumentParser(description="FireMind voluntary P2P Kimodo worker")
    parser.add_argument("--re-enroll", action="store_true", help="Create a new worker identity using the enrollment token.")
    args = parser.parse_args()

    global API_BASE
    try:
        API_BASE = validate_api_base(API_BASE)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2

    try:
        resolve_kimodo_cli()
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 2

    timeout = httpx.Timeout(connect=20, read=120, write=60, pool=20)
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        worker = None if args.re_enroll else _load_worker()
        if worker is None:
            try:
                worker = register_worker(client)
            except Exception as exc:
                print(str(exc), file=sys.stderr)
                return 1

        print("FireMind P2P worker is active. Press Ctrl+C to stop.")
        try:
            while True:
                heartbeat(client, worker)
                response = client.get(
                    f"{API_BASE}/v1/p2p/workers/{worker['worker_id']}/next",
                    headers=_headers(worker),
                )
                if response.status_code == 204:
                    time.sleep(3)
                    continue
                response.raise_for_status()
                job = response.json()
                try:
                    process_job(client, worker, job)
                except Exception as exc:
                    print("Task failed:", str(exc)[:240], file=sys.stderr)
        except KeyboardInterrupt:
            print("\nFireMind P2P worker stopped.")
        except Exception as exc:
            print("Worker stopped:", str(exc)[:240], file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
