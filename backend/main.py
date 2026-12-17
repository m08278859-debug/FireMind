import base64
import hmac
import os
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from security_core import inspect_assistant_text, inspect_user_text
from model_connector import get_model, list_models
from usage_store import (
    check_request_rate, derive_install_hash, get_usage_snapshot,
    reserve_feature, settle_reservation, QuotaExceeded, RateLimitExceeded,
)
from media_generation import (
    generate_image as run_image_generation,
    generate_video as run_video_generation,
    media_configuration_status,
    blocked_media_prompt_reason,
    MediaProviderNotConfigured,
)
from motion_generation import blocked_motion_prompt_reason
from p2p_mesh import (
    admin_workers,
    authenticate_worker,
    claim_job,
    complete_job,
    enqueue_job,
    enrollment_token_matches,
    fail_job,
    get_job,
    heartbeat_worker,
    online_workers,
    queued_jobs,
    register_worker,
    revoke_worker,
    terminal_jobs_pending_quota_settlement,
    mark_quota_settled,
)

LLAMA_SERVER_URL = os.getenv("LLAMA_SERVER_URL", "http://127.0.0.1:8080").rstrip("/")
FIREMIND_API_KEY = os.getenv("FIREMIND_API_KEY", "").strip()
FIREMIND_ENV = os.getenv("FIREMIND_ENV", "production").strip().lower()
FIREMIND_ID_PEPPER = os.getenv("FIREMIND_ID_PEPPER", "").strip()
FIREMIND_USAGE_DB = os.getenv("FIREMIND_USAGE_DB", "/data/usage.sqlite3").strip()
FIREMIND_P2P_ENABLED = os.getenv("FIREMIND_P2P_ENABLED", "0").strip() == "1"
FIREMIND_P2P_ENROLLMENT_TOKEN = os.getenv("FIREMIND_P2P_ENROLLMENT_TOKEN", "").strip()
FIREMIND_P2P_ADMIN_TOKEN = os.getenv("FIREMIND_P2P_ADMIN_TOKEN", "").strip()
# Deliberate release gate: this remains false until the complete security core,
# privacy review, and deployment audit are actually implemented and verified.
PUBLIC_INFERENCE_APPROVED = False
_PLACEHOLDER_KEYS = {
    "",
    "replace-this-with-a-long-random-secret",
    "replace_with_unique_random_64_char_secret_not_this_text",
}
ALLOWED_ORIGINS = [
    item.strip()
    for item in os.getenv("FIREMIND_ALLOWED_ORIGINS", "").split(",")
    if item.strip() and item.strip() != "*"
]

app = FastAPI(
    title="FireMind API",
    version="0.2.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

# Native Android clients do not need CORS. Browser clients must explicitly list
# their HTTPS origins; wildcard origins are deliberately ignored.
if ALLOWED_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )


@app.middleware("http")
async def privacy_and_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    return response


def require_auth(authorization: str | None) -> None:
    # Fail closed. A missing or example key must never disable authentication.
    if (FIREMIND_API_KEY in _PLACEHOLDER_KEYS
            or FIREMIND_API_KEY.lower().startswith(("replace_", "replace-"))
            or len(FIREMIND_API_KEY) < 32):
        raise HTTPException(
            status_code=503,
            detail="API authentication is not configured; inference is disabled",
        )

    expected = f"Bearer {FIREMIND_API_KEY}"
    if authorization is None or not hmac.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


def require_install_identity(install_id: str | None) -> str:
    try:
        return derive_install_hash(install_id, FIREMIND_ID_PEPPER)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Installation quota tracking is not configured") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="A valid installation ID is required") from exc


def reconcile_p2p_quota_reservations() -> None:
    """Settle terminal P2P jobs even when the Android client closed before polling."""
    try:
        jobs = terminal_jobs_pending_quota_settlement()
    except Exception:
        # Keep normal chat/model endpoints available if the optional P2P store is unavailable.
        return
    for job in jobs:
        try:
            reservation_id = job.get("reservation_id")
            identity = job.get("requester_hash")
            if not isinstance(reservation_id, str) or not reservation_id:
                continue
            if not isinstance(identity, str) or not identity:
                continue
            settle_reservation(
                identity,
                reservation_id,
                success=job.get("status") == "completed",
                db_path=FIREMIND_USAGE_DB,
            )
            mark_quota_settled(str(job["job_id"]))
        except Exception:
            # The next authenticated request will retry this idempotent settlement.
            continue


def enforce_request_rate(client_hash: str, *, limit: int = 30) -> None:
    try:
        check_request_rate(client_hash, FIREMIND_USAGE_DB, limit=limit)
    except RateLimitExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Try again shortly.",
            headers={"Retry-After": str(exc.retry_after)},
        ) from exc


@app.get("/")
async def root() -> dict[str, str]:
    return {"name": "FireMind API", "status": "gateway-online"}


@app.get("/health")
async def health() -> JSONResponse:
    route = get_model()
    if route.health_path is None:
        # Some hosted inference routers do not expose a separate health route.
        model_status = "configured_unverified"
    else:
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(
                    f"{route.base_url}{route.health_path}",
                    headers=route.headers(),
                )
            model_status = "ready" if response.is_success else "starting"
        except (httpx.HTTPError, RuntimeError):
            model_status = "unavailable"

    status_code = 200 if model_status in {"ready", "configured_unverified"} else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "gateway": "online",
            "model_server": model_status,
            "default_model": route.model_id,
        },
    )


@app.get("/v1/models")
async def models(
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> dict[str, Any]:
    require_auth(authorization)
    require_install_identity(install_id)
    return list_models()


@app.get("/v1/usage")
async def usage(
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> dict[str, Any]:
    require_auth(authorization)
    identity = require_install_identity(install_id)
    reconcile_p2p_quota_reservations()
    snapshot = get_usage_snapshot(identity, FIREMIND_USAGE_DB)
    media_status = media_configuration_status()
    p2p_peers = online_workers()
    p2p_capability_ready = "kimodo-soma-rp-v1.2-bvh" in p2p_peers["capabilities"]
    production_gate_open = FIREMIND_ENV != "production" or PUBLIC_INFERENCE_APPROVED
    snapshot["features"]["deep_reasoning"]["enabled"] = False
    snapshot["features"]["image_generation"]["configured"] = media_status["image"]["configured"]
    snapshot["features"]["video_generation"]["configured"] = media_status["video"]["configured"]
    snapshot["features"]["image_generation"]["enabled"] = media_status["image"]["configured"] and production_gate_open
    snapshot["features"]["video_generation"]["enabled"] = media_status["video"]["configured"] and production_gate_open
    snapshot["features"]["image_generation"]["model"] = media_status["image"]["model"]
    snapshot["features"]["video_generation"]["model"] = media_status["video"]["model"]
    snapshot["features"]["animation_generation"]["configured"] = bool(
        FIREMIND_P2P_ENABLED and p2p_capability_ready
    )
    snapshot["features"]["animation_generation"]["enabled"] = bool(
        FIREMIND_P2P_ENABLED and p2p_capability_ready and production_gate_open
    )
    snapshot["features"]["animation_generation"]["model"] = "Kimodo v1.2 via FireMind P2P"
    snapshot["object"] = "firemind.usage"
    snapshot["notice"] = (
        "Media prompts are sent to the configured external inference provider. "
        "Generated bytes are returned directly and are not saved by this gateway."
    )
    return snapshot


def _validate_messages(payload: Any) -> list[dict[str, str]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("messages"), list):
        raise HTTPException(status_code=400, detail="Expected a messages array")

    incoming = payload["messages"]
    if not incoming or len(incoming) > 40:
        raise HTTPException(status_code=400, detail="Expected between 1 and 40 messages")

    validated: list[dict[str, str]] = []
    total_chars = 0

    for item in incoming:
        if not isinstance(item, dict):
            raise HTTPException(status_code=400, detail="Each message must be an object")

        # Clients cannot inject system/developer instructions or tool calls.
        role = item.get("role")
        content = item.get("content")
        if role not in {"user", "assistant"} or not isinstance(content, str):
            raise HTTPException(status_code=400, detail="Only plain user/assistant text messages are supported")

        if len(content) > 8_000:
            raise HTTPException(status_code=413, detail="A message is too long")

        total_chars += len(content)
        if total_chars > 24_000:
            raise HTTPException(status_code=413, detail="Conversation text is too large")

        validated.append({"role": role, "content": content})

    if not any(item["role"] == "user" for item in validated):
        raise HTTPException(status_code=400, detail="At least one user message is required")

    return validated


def _blocked_response(message: str, category: str) -> JSONResponse:
    return JSONResponse(
        status_code=200,
        content={
            "id": "firemind-policy",
            "object": "chat.completion",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": message},
                    "finish_reason": "content_filter",
                }
            ],
            "firemind": {"blocked": True, "category": category},
        },
    )


@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> JSONResponse:
    require_auth(authorization)
    install_identity = require_install_identity(install_id)
    enforce_request_rate(install_identity)

    if FIREMIND_ENV == "production" and not PUBLIC_INFERENCE_APPROVED:
        raise HTTPException(
            status_code=503,
            detail="Public inference is disabled until the security core and legal/security review are complete",
        )

    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")

    raw_body = await request.body()
    if len(raw_body) > 100_000:
        raise HTTPException(status_code=413, detail="Request is too large")

    try:
        payload: Any = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from exc

    messages = _validate_messages(payload)
    requested_model = payload.get("model")
    if requested_model is not None and not isinstance(requested_model, str):
        raise HTTPException(status_code=400, detail="model must be a model ID string")
    try:
        route = get_model(requested_model)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Requested model is not available") from exc

    # The 45 deterministic local rules run before any model request.
    # Six external model providers remain disabled; no prompts leave this host.
    for message in messages:
        if message["role"] != "user":
            continue
        decision = inspect_user_text(message["content"])
        if decision.blocked:
            return _blocked_response(decision.reply, decision.category)

    model_payload = {
        "model": route.upstream_model,
        "messages": messages,
        "max_tokens": 512,
        "temperature": 0.7,
        "stream": False,
    }
    try:
        route_headers = route.headers()
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="Selected model provider is not configured") from exc

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
            upstream = await client.post(
                f"{route.base_url}/v1/chat/completions",
                json=model_payload,
                headers=route_headers,
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Model response timed out") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Model server is unavailable") from exc

    if not upstream.is_success:
        # Do not expose host paths, stack traces, or raw provider diagnostics.
        raise HTTPException(status_code=503, detail="Model service returned an error")
    upstream_body = getattr(upstream, "content", b"") or b""
    if len(upstream_body) > 1_000_000:
        raise HTTPException(status_code=502, detail="Model service response is too large")

    try:
        result = upstream.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Model service returned an invalid response") from exc

    if not isinstance(result, dict) or not isinstance(result.get("choices"), list) or not result["choices"]:
        raise HTTPException(status_code=502, detail="Model service returned an invalid response")

    first_choice = result["choices"][0]
    if not isinstance(first_choice, dict) or not isinstance(first_choice.get("message"), dict):
        raise HTTPException(status_code=502, detail="Model service returned an invalid response")
    answer_text = first_choice["message"].get("content")
    if not isinstance(answer_text, str):
        raise HTTPException(status_code=502, detail="Model service returned a non-text response")
    if len(answer_text) > 20_000:
        raise HTTPException(status_code=502, detail="Model service response is too long")

    # Re-check the model output before returning it to the client.
    output_decision = inspect_assistant_text(answer_text)
    if output_decision.blocked:
        return _blocked_response(output_decision.reply, output_decision.category)

    # Present the FireMind registry ID to clients, not the upstream provider's
    # internal model identifier. Never expose provider credentials or URLs.
    result["model"] = route.model_id

    # The gateway does not persist prompts or completions and does not log their
    # contents. The operating system, reverse proxy, host, or model runtime may
    # still have separate logs/snapshots unless separately configured.
    return JSONResponse(status_code=200, content=result)

async def _media_generation(
    request: Request,
    *,
    feature: str,
    authorization: str | None,
    install_id: str | None,
) -> JSONResponse:
    require_auth(authorization)
    identity = require_install_identity(install_id)

    if FIREMIND_ENV == "production" and not PUBLIC_INFERENCE_APPROVED:
        raise HTTPException(
            status_code=503,
            detail="Media generation is disabled until the release and privacy review is complete",
        )

    enforce_request_rate(identity, limit=5)
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")

    raw_body = await request.body()
    if len(raw_body) > 8_000:
        raise HTTPException(status_code=413, detail="Generation request is too large")
    try:
        payload: Any = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Expected a JSON object")
    prompt = payload.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 3_000:
        raise HTTPException(status_code=400, detail="Prompt must contain 1 to 3000 characters")
    prompt = prompt.strip()

    policy = inspect_user_text(prompt)
    if policy.blocked:
        raise HTTPException(status_code=400, detail=policy.reply)
    media_policy_reason = blocked_media_prompt_reason(prompt)
    if media_policy_reason:
        raise HTTPException(status_code=400, detail=media_policy_reason)

    provider_status = media_configuration_status()
    status_key = "image" if feature == "image_generation" else "video"
    if not provider_status[status_key]["configured"]:
        raise HTTPException(status_code=503, detail="The media provider is not configured on the FireMind server")

    try:
        reservation_id = reserve_feature(identity, feature, FIREMIND_USAGE_DB)
    except QuotaExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=f"The {feature} quota ({exc.limit}) has been exhausted for this installation",
        ) from exc

    consumed = False
    try:
        generator = run_image_generation if feature == "image_generation" else run_video_generation
        media_bytes = await run_in_threadpool(generator, prompt)
        if not isinstance(media_bytes, bytes) or not media_bytes:
            raise RuntimeError("The provider returned an empty media result")

        settle_reservation(identity, reservation_id, success=True, db_path=FIREMIND_USAGE_DB)
        consumed = True
        max_bytes = 12 * 1024 * 1024 if feature == "image_generation" else 22 * 1024 * 1024
        if len(media_bytes) > max_bytes:
            raise HTTPException(status_code=502, detail="The generated file exceeds the FireMind response limit")

        snapshot = get_usage_snapshot(identity, FIREMIND_USAGE_DB)
        return JSONResponse(
            status_code=200,
            content={
                "object": "firemind.generated_media",
                "type": "image" if feature == "image_generation" else "video",
                "mime_type": "image/png" if feature == "image_generation" else "video/mp4",
                "content_base64": base64.b64encode(media_bytes).decode("ascii"),
                "quota": {
                    "limit": snapshot["features"][feature]["limit"],
                    "used": snapshot["features"][feature]["used"],
                    "remaining": snapshot["features"][feature]["remaining"],
                },
                "storage": "not_persisted_by_gateway",
            },
        )
    except HTTPException:
        if not consumed:
            settle_reservation(identity, reservation_id, success=False, db_path=FIREMIND_USAGE_DB)
        raise
    except MediaProviderNotConfigured as exc:
        if not consumed:
            settle_reservation(identity, reservation_id, success=False, db_path=FIREMIND_USAGE_DB)
        raise HTTPException(status_code=503, detail="The media provider is not configured") from exc
    except Exception as exc:
        if not consumed:
            settle_reservation(identity, reservation_id, success=False, db_path=FIREMIND_USAGE_DB)
        raise HTTPException(status_code=502, detail="The media provider could not complete generation") from exc


@app.post("/v1/generations/image")
async def generate_image_endpoint(
    request: Request,
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> JSONResponse:
    return await _media_generation(request, feature="image_generation", authorization=authorization, install_id=install_id)


@app.post("/v1/generations/video")
async def generate_video_endpoint(
    request: Request,
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> JSONResponse:
    return await _media_generation(request, feature="video_generation", authorization=authorization, install_id=install_id)




def _p2p_release_enabled() -> bool:
    # Production remains fail-closed until an adult operator completes deployment,
    # privacy, provider, and peer-node review.
    gate_open = FIREMIND_ENV != "production" or PUBLIC_INFERENCE_APPROVED
    return bool(FIREMIND_P2P_ENABLED and gate_open)


def _require_peer(worker_id: str | None, authorization: str | None) -> str:
    if not _p2p_release_enabled():
        raise HTTPException(status_code=503, detail="P2P worker access is disabled by the server operator or production release gate")
    if not worker_id or len(worker_id) > 80:
        raise HTTPException(status_code=400, detail="A valid worker ID is required")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Worker token is required")
    token = authorization[7:].strip()
    if not authenticate_worker(worker_id, token):
        raise HTTPException(status_code=401, detail="Worker token is invalid or revoked")
    return worker_id


@app.get("/v1/p2p/status")
async def p2p_status(
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> dict[str, Any]:
    require_auth(authorization)
    identity = require_install_identity(install_id)
    reconcile_p2p_quota_reservations()
    enforce_request_rate(identity, limit=20)
    peers = online_workers()
    return {
        "object": "firemind.p2p_status",
        "enabled": _p2p_release_enabled(),
        "transport": "brokered_peer_compute_v1",
        "direct_peer_transport": False,
        "online_workers": peers["count"],
        "capabilities": peers["capabilities"],
        "queued_jobs": queued_jobs(),
        "notice": (
            "Volunteer peers perform inference locally. The gateway currently acts "
            "as rendezvous and relays task inputs and result files; direct WebRTC/libp2p "
            "data channels and DHT discovery are not implemented."
        ),
    }


@app.post("/v1/p2p/workers/register")
async def p2p_register_worker(
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    if not _p2p_release_enabled():
        raise HTTPException(status_code=503, detail="P2P workers are disabled by the server operator or production release gate")
    if not enrollment_token_matches(FIREMIND_P2P_ENROLLMENT_TOKEN, FIREMIND_P2P_ENROLLMENT_TOKEN):
        raise HTTPException(status_code=503, detail="P2P worker enrollment is not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Worker enrollment token is required")
    candidate = authorization[7:].strip()
    if not enrollment_token_matches(candidate, FIREMIND_P2P_ENROLLMENT_TOKEN):
        raise HTTPException(status_code=401, detail="Enrollment token is invalid")

    raw_body = await request.body()
    if len(raw_body) > 4_000:
        raise HTTPException(status_code=413, detail="Worker registration is too large")
    try:
        payload: Any = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Expected a JSON object")
    try:
        return register_worker(payload.get("worker_name"), payload.get("capabilities"))
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail="P2P worker token hashing is not configured") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)[:160]) from exc


def _require_p2p_admin(authorization: str | None) -> None:
    admin_token = FIREMIND_P2P_ADMIN_TOKEN
    if (
        len(admin_token) < 32
        or admin_token.lower().startswith(("replace_", "replace-", "change_me", "changeme", "example"))
    ):
        raise HTTPException(status_code=503, detail="P2P admin authorization is not configured")
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="P2P admin token is required")
    if not hmac.compare_digest(
        authorization[7:].strip().encode("utf-8"),
        admin_token.encode("utf-8"),
    ):
        raise HTTPException(status_code=401, detail="P2P admin token is invalid")


@app.get("/v1/p2p/admin/workers")
async def p2p_admin_workers(
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _require_p2p_admin(authorization)
    return {"object": "firemind.p2p_workers", "workers": admin_workers()}


@app.post("/v1/p2p/admin/workers/{worker_id}/revoke")
async def p2p_admin_revoke_worker(
    worker_id: str,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _require_p2p_admin(authorization)
    if not revoke_worker(worker_id):
        raise HTTPException(status_code=404, detail="Worker not found or already revoked")
    return {"worker_id": worker_id, "status": "revoked"}


@app.post("/v1/p2p/workers/{worker_id}/heartbeat")
async def p2p_worker_heartbeat(
    worker_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _require_peer(worker_id, authorization)
    raw_body = await request.body()
    if len(raw_body) > 2_000:
        raise HTTPException(status_code=413, detail="Heartbeat payload is too large")
    active_job_id = None
    if raw_body:
        try:
            payload = await request.json()
            if isinstance(payload, dict):
                active_job_id = payload.get("active_job_id")
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid heartbeat JSON") from exc
    if active_job_id is not None and (not isinstance(active_job_id, str) or len(active_job_id) > 80):
        raise HTTPException(status_code=400, detail="Invalid active job ID")
    if not heartbeat_worker(worker_id, active_job_id):
        raise HTTPException(status_code=404, detail="Worker registration no longer exists")
    return {"ok": True, "lease_seconds": 120}


@app.get("/v1/p2p/workers/{worker_id}/next")
async def p2p_worker_next(
    worker_id: str,
    authorization: str | None = Header(default=None),
) -> Response:
    _require_peer(worker_id, authorization)
    heartbeat_worker(worker_id)
    job = claim_job(worker_id)
    if job is None:
        return Response(status_code=204)
    return JSONResponse(status_code=200, content=job)


@app.post("/v1/p2p/workers/{worker_id}/jobs/{job_id}/complete")
async def p2p_worker_complete(
    worker_id: str,
    job_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _require_peer(worker_id, authorization)
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")
    raw_body = await request.body()
    if len(raw_body) > 34 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="P2P result upload is too large")
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid result JSON") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("result_base64"), str):
        raise HTTPException(status_code=400, detail="result_base64 is required")
    try:
        result = complete_job(worker_id, job_id, payload["result_base64"])
        heartbeat_worker(worker_id)
        return result
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)[:180]) from exc


@app.post("/v1/p2p/workers/{worker_id}/jobs/{job_id}/fail")
async def p2p_worker_fail(
    worker_id: str,
    job_id: str,
    request: Request,
    authorization: str | None = Header(default=None),
) -> dict[str, Any]:
    _require_peer(worker_id, authorization)
    raw_body = await request.body()
    if len(raw_body) > 2_000:
        raise HTTPException(status_code=413, detail="Worker error report is too large")
    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid failure JSON") from exc
    message = payload.get("error", "Worker could not process the task") if isinstance(payload, dict) else ""
    if not isinstance(message, str):
        message = "Worker could not process the task"
    try:
        state = fail_job(worker_id, job_id, message)
        heartbeat_worker(worker_id)
        return {"job_id": job_id, "status": state}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)[:160]) from exc


@app.get("/v1/animation/models")
async def animation_models(
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> dict[str, Any]:
    require_auth(authorization)
    identity = require_install_identity(install_id)
    reconcile_p2p_quota_reservations()
    enforce_request_rate(identity, limit=20)
    peers = online_workers()
    capability = "kimodo-soma-rp-v1.2-bvh"
    ready = _p2p_release_enabled() and capability in peers["capabilities"]
    return {
        "object": "firemind.animation_models",
        "data": [
            {
                "id": "kimodo-3d",
                "display_name": "Kimodo v1.2 • P2P 3D Motion",
                "provider": "FireMind P2P worker network",
                "configured": capability in peers["capabilities"] and FIREMIND_P2P_ENABLED,
                "enabled": ready,
                "outputs": ["bvh"],
                "targets": ["Blender"],
                "description": (
                    "Official NVIDIA Kimodo-SOMA-RP-v1.2 runs on a volunteer GPU peer. "
                    "The peer returns a BVH skeleton animation; retargeting is a separate step."
                ),
            }
        ],
        "p2p": {
            "enabled": _p2p_release_enabled(),
            "online_workers": peers["count"],
            "available_capabilities": peers["capabilities"],
            "queued_jobs": queued_jobs(),
            "transport": "brokered_peer_compute_v1",
            "direct_peer_transport": False,
        },
        "tools": {
            "blender": "imports_bvh; retargeting requires a compatible armature",
            "blockbench": "editor_available; BVH animation import is not built in",
            "source_filmmaker": "not_yet_supported",
        },
        "release_gate_open": FIREMIND_ENV != "production" or PUBLIC_INFERENCE_APPROVED,
    }


@app.post("/v1/animation/generate")
async def animation_generate(
    request: Request,
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> JSONResponse:
    require_auth(authorization)
    identity = require_install_identity(install_id)
    reconcile_p2p_quota_reservations()
    enforce_request_rate(identity, limit=3)

    if not _p2p_release_enabled():
        raise HTTPException(
            status_code=503,
            detail="P2P animation is disabled by the server operator or production release gate",
        )

    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/json":
        raise HTTPException(status_code=415, detail="Content-Type must be application/json")
    raw_body = await request.body()
    if len(raw_body) > 8_000:
        raise HTTPException(status_code=413, detail="Animation request is too large")
    try:
        payload: Any = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Expected a JSON object")

    model_id = payload.get("model")
    prompt = payload.get("prompt")
    output_format = payload.get("output_format", "bvh")
    duration = payload.get("duration_seconds", 4.0)
    if model_id != "kimodo-3d":
        raise HTTPException(status_code=400, detail="This P2P build currently supports Kimodo 3D motion only")
    if output_format != "bvh":
        raise HTTPException(status_code=400, detail="The P2P Kimodo worker exports BVH only")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 1_600:
        raise HTTPException(status_code=400, detail="Prompt must contain 1 to 1600 characters")
    try:
        duration = float(duration)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="duration_seconds must be a number") from exc
    if not 1.0 <= duration <= 10.0:
        raise HTTPException(status_code=400, detail="Duration must be between 1 and 10 seconds")

    prompt = prompt.strip()
    policy = inspect_user_text(prompt)
    if policy.blocked:
        raise HTTPException(status_code=400, detail=policy.reply)
    motion_policy_reason = blocked_motion_prompt_reason(prompt)
    if motion_policy_reason:
        raise HTTPException(status_code=400, detail=motion_policy_reason)

    try:
        reservation_id = reserve_feature(identity, "animation_generation", FIREMIND_USAGE_DB)
    except QuotaExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=f"The animation generation quota ({exc.limit}) has been exhausted for this installation",
        ) from exc

    try:
        job_id = enqueue_job(
            requester_hash=identity,
            reservation_id=reservation_id,
            model_id=model_id,
            capability="kimodo-soma-rp-v1.2-bvh",
            output_format=output_format,
            payload={"prompt": prompt, "duration_seconds": duration},
        )
    except LookupError as exc:
        settle_reservation(identity, reservation_id, success=False, db_path=FIREMIND_USAGE_DB)
        raise HTTPException(status_code=503, detail="No compatible P2P worker is online. Start a trusted Kimodo worker first.") from exc
    except RuntimeError as exc:
        settle_reservation(identity, reservation_id, success=False, db_path=FIREMIND_USAGE_DB)
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    return JSONResponse(
        status_code=202,
        content={
            "object": "firemind.p2p_job",
            "job_id": job_id,
            "status": "queued",
            "model": model_id,
            "format": output_format,
            "network": "brokered_peer_compute_v1",
            "notice": "A volunteer P2P worker runs the model on its own machine; the phone does not download the model weights.",
        },
    )


@app.get("/v1/animation/jobs/{job_id}")
async def animation_job_status(
    job_id: str,
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> JSONResponse:
    require_auth(authorization)
    identity = require_install_identity(install_id)
    reconcile_p2p_quota_reservations()
    enforce_request_rate(identity, limit=40)
    job = get_job(job_id, identity)
    if job is None:
        raise HTTPException(status_code=404, detail="Animation job not found")
    if job["status"] == "completed":
        settle_reservation(identity, job["reservation_id"], success=True, db_path=FIREMIND_USAGE_DB)
    elif job["status"] in {"failed", "cancelled"}:
        settle_reservation(identity, job["reservation_id"], success=False, db_path=FIREMIND_USAGE_DB)

    return JSONResponse(
        status_code=200,
        content={
            "object": "firemind.p2p_job",
            "job_id": job_id,
            "status": job["status"],
            "model": job["model"],
            "format": job["format"],
            "content_base64": job["content_base64"],
            "sha256": job["sha256"],
            "bytes": job["bytes"],
            "error": job["error"],
        },
    )
