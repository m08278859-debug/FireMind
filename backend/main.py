import base64
import hmac
import os
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from safety_pipeline import (
    inspect_chat_input, inspect_chat_output, inspect_generation_prompt,
    safety_status, visual_output_review_available,
)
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
from motion_generation import (
    motion_configuration_status,
    blocked_motion_prompt_reason,
    generate_kimodo_motion,
    generate_uthana_motion,
    MotionProviderNotConfigured,
    MotionProviderError,
)
from firemotion_router import (
    firemotion_catalog_status,
    resolve_firemotion_engine,
    FireMotionRouteUnavailable,
)
from firemotion_prompts import build_firemotion_prompt

LLAMA_SERVER_URL = os.getenv("LLAMA_SERVER_URL", "http://127.0.0.1:8080").rstrip("/")
FIREMIND_API_KEY = os.getenv("FIREMIND_API_KEY", "").strip()
FIREMIND_ENV = os.getenv("FIREMIND_ENV", "production").strip().lower()
FIREMIND_ID_PEPPER = os.getenv("FIREMIND_ID_PEPPER", "").strip()
FIREMIND_USAGE_DB = os.getenv("FIREMIND_USAGE_DB", "/data/usage.sqlite3").strip()
FIREMIND_SYSTEM_POLICY = (
    "Ты — FireMind, безопасный помощник для подростковой аудитории. "
    "Не создавай откровенный сексуальный контент и не давай инструкции по самоповреждению, "
    "насилию, оружию, опасным веществам, травле, нарушению приватности или кибератакам. "
    "Не давай медицинских, юридических и финансовых рекомендаций. "
    "Не проси личные данные, пароли или ключи. "
    "Если пользователь сообщает, что ему небезопасно, поддержи его и предложи обратиться "
    "к надёжному взрослому; при непосредственной опасности — в местную экстренную службу."
)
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
    snapshot = get_usage_snapshot(identity, FIREMIND_USAGE_DB)
    media_status = media_configuration_status()
    motion_status = motion_configuration_status()
    production_gate_open = FIREMIND_ENV != "production" or PUBLIC_INFERENCE_APPROVED
    snapshot["features"]["deep_reasoning"]["enabled"] = False
    snapshot["features"]["image_generation"]["configured"] = media_status["image"]["configured"]
    snapshot["features"]["video_generation"]["configured"] = media_status["video"]["configured"]
    snapshot["features"]["image_generation"]["enabled"] = media_status["image"]["configured"] and production_gate_open and visual_output_review_available()
    snapshot["features"]["video_generation"]["enabled"] = media_status["video"]["configured"] and production_gate_open and visual_output_review_available()
    snapshot["features"]["image_generation"]["model"] = media_status["image"]["model"]
    snapshot["features"]["video_generation"]["model"] = media_status["video"]["model"]
    snapshot["features"]["animation_generation"]["configured"] = any(
        item["configured"] for item in motion_status.values()
    )
    snapshot["features"]["animation_generation"]["enabled"] = bool(
        any(item["configured"] for item in motion_status.values()) and production_gate_open and visual_output_review_available()
    )
    snapshot["safety"] = safety_status()
    snapshot["features"]["animation_generation"]["model"] = "kimodo + optional uthana"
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
        # Every history entry comes from the client and is therefore untrusted,
        # even when the client labels it as an earlier assistant response.
        decision = inspect_chat_input(message["content"])
        if decision.blocked:
            return _blocked_response(decision.reply, decision.category)

    model_payload = {
        "model": route.upstream_model,
        "messages": [{"role": "system", "content": FIREMIND_SYSTEM_POLICY}, *messages],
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
    output_decision = inspect_chat_output(answer_text)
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

    policy = inspect_generation_prompt(prompt, "image" if feature == "image_generation" else "video")
    if policy.blocked:
        raise HTTPException(status_code=400, detail=policy.reply)
    media_policy_reason = blocked_media_prompt_reason(prompt)
    if media_policy_reason:
        raise HTTPException(status_code=400, detail=media_policy_reason)
    if not visual_output_review_available():
        raise HTTPException(status_code=503, detail="Image/video generation is disabled until generated media can be independently safety-reviewed")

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



@app.get("/v1/animation/models")
async def animation_models(
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> dict[str, Any]:
    require_auth(authorization)
    identity = require_install_identity(install_id)
    enforce_request_rate(identity, limit=20)

    gate_open = FIREMIND_ENV != "production" or PUBLIC_INFERENCE_APPROVED
    catalog = firemotion_catalog_status()
    enabled = bool(catalog["configured"] and gate_open and visual_output_review_available())
    return {
        "object": "firemind.animation_models",
        "data": [
            {
                "id": "firemotion",
                "display_name": "FireMotion — автоматическая студия анимации",
                "provider": "FireMind automatic router",
                "configured": catalog["configured"],
                "enabled": enabled,
                "outputs": catalog["outputs"],
                "targets": ["Blender", "Blockbench", "video"],
                "description": (
                    "Один запрос. FireMotion автоматически выбирает подходящий внутренний "
                    "движок по формату результата и настройкам сервера."
                ),
            }
        ],
        "engines": catalog["engines"],
        "paid_auto_routing": catalog["paid_auto_routing"],
        "tools": {
            "blockbench": "bundled_editor_not_automatic_renderer",
            "blender": "imports_glb_bvh_and_fbx_manual_or_operator_pipeline",
            "source_filmmaker": "not_yet_supported",
        },
        "release_gate_open": gate_open,
        "safety": safety_status(),
    }


@app.post("/v1/animation/generate")
async def animation_generate(
    request: Request,
    authorization: str | None = Header(default=None),
    install_id: str | None = Header(default=None, alias="X-FireMind-Install-ID"),
) -> JSONResponse:
    require_auth(authorization)
    identity = require_install_identity(install_id)
    enforce_request_rate(identity, limit=3)

    if FIREMIND_ENV == "production" and not PUBLIC_INFERENCE_APPROVED:
        raise HTTPException(
            status_code=503,
            detail="Cloud generation is disabled until the project privacy and security review is complete",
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

    requested_model = payload.get("model")
    prompt = payload.get("prompt")
    output_format = payload.get("output_format", "glb")
    duration = payload.get("duration_seconds", 4.0)
    if not isinstance(requested_model, str) or requested_model not in {
        "firemotion", "auto", "kimodo-3d", "uthana-3d", "wan-video"
    }:
        raise HTTPException(status_code=400, detail="Unknown FireMotion model")
    if not isinstance(output_format, str):
        raise HTTPException(status_code=400, detail="output_format must be a string")
    output_format = output_format.strip().lower()
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 1_600:
        raise HTTPException(status_code=400, detail="Prompt must contain 1 to 1600 characters")
    try:
        duration = float(duration)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="duration_seconds must be a number") from exc
    if not 1.0 <= duration <= 10.0:
        raise HTTPException(status_code=400, detail="Duration must be between 1 and 10 seconds")

    if requested_model in {"firemotion", "auto"}:
        try:
            model_id = resolve_firemotion_engine(output_format, duration_seconds=duration)
        except FireMotionRouteUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        model_id = requested_model
    if model_id == "uthana-3d" and duration > 9.0:
        raise HTTPException(status_code=400, detail="Uthana supports clips up to 9 seconds")

    prompt = prompt.strip()
    task_type = "video" if model_id == "wan-video" else "animation"
    try:
        provider_prompt = build_firemotion_prompt(prompt, output_format)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Screen both the user's original brief and the final provider prompt. The
    # latter includes fixed director guidance and is subject to the same rules.
    policy = inspect_generation_prompt(prompt, task_type)
    final_policy = inspect_generation_prompt(provider_prompt, task_type)
    if policy.blocked or final_policy.blocked:
        blocked = policy if policy.blocked else final_policy
        raise HTTPException(status_code=400, detail=blocked.reply)
    media_policy_reason = blocked_media_prompt_reason(provider_prompt)
    motion_policy_reason = blocked_motion_prompt_reason(provider_prompt)
    if media_policy_reason or motion_policy_reason:
        raise HTTPException(status_code=400, detail=media_policy_reason or motion_policy_reason)
    if not visual_output_review_available():
        raise HTTPException(status_code=503, detail="Animation/video generation is disabled until generated media can be independently safety-reviewed")

    if model_id == "kimodo-3d":
        if output_format not in {"glb", "bvh"}:
            raise HTTPException(status_code=400, detail="Kimodo output must be GLB or BVH")
        if not motion_configuration_status()["kimodo"]["configured"]:
            raise HTTPException(status_code=503, detail="The FireMotion Kimodo provider is not configured on the server")
        feature = "animation_generation"
    elif model_id == "uthana-3d":
        if output_format not in {"glb", "fbx"}:
            raise HTTPException(status_code=400, detail="Uthana output must be GLB or FBX")
        if not motion_configuration_status()["uthana"]["configured"]:
            raise HTTPException(status_code=503, detail="The optional paid Uthana model is not enabled by the server operator")
        feature = "animation_generation"
    else:
        if output_format != "mp4":
            raise HTTPException(status_code=400, detail="Wan video output must be MP4")
        if not media_configuration_status()["video"]["configured"]:
            raise HTTPException(status_code=503, detail="The video provider is not configured on the server")
        feature = "video_generation"

    try:
        reservation_id = reserve_feature(identity, feature, FIREMIND_USAGE_DB)
    except QuotaExceeded as exc:
        raise HTTPException(
            status_code=429,
            detail=f"The {feature} quota ({exc.limit}) has been exhausted for this installation",
        ) from exc

    consumed = False
    try:
        if model_id == "kimodo-3d":
            result = await generate_kimodo_motion(
                provider_prompt,
                duration_seconds=duration,
                output_format=output_format,
            )
            media_bytes = result["bytes"]
            mime_type = result["mime_type"]
            file_name = result["file_name"]
            output_type = "3d_animation"
        elif model_id == "uthana-3d":
            result = await generate_uthana_motion(
                provider_prompt,
                duration_seconds=duration,
                output_format=output_format,
            )
            media_bytes = result["bytes"]
            mime_type = result["mime_type"]
            file_name = result["file_name"]
            output_type = "3d_animation"
        else:
            media_bytes = await run_in_threadpool(run_video_generation, provider_prompt)
            mime_type = "video/mp4"
            file_name = "FireMotion-video.mp4"
            output_type = "video"

        if not isinstance(media_bytes, bytes) or not media_bytes:
            raise RuntimeError("The provider returned an empty result")
        max_bytes = 30 * 1024 * 1024
        if len(media_bytes) > max_bytes:
            raise HTTPException(status_code=502, detail="The generated file exceeds the FireMind response limit")

        settle_reservation(identity, reservation_id, success=True, db_path=FIREMIND_USAGE_DB)
        consumed = True
        snapshot = get_usage_snapshot(identity, FIREMIND_USAGE_DB)
        return JSONResponse(
            status_code=200,
            content={
                "object": "firemind.generated_animation",
                "type": output_type,
                "model": "firemotion" if requested_model in {"firemotion", "auto"} else model_id,
                "engine": model_id,
                "format": output_format,
                "mime_type": mime_type,
                "file_name": file_name,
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
    except (MotionProviderNotConfigured, MediaProviderNotConfigured) as exc:
        if not consumed:
            settle_reservation(identity, reservation_id, success=False, db_path=FIREMIND_USAGE_DB)
        raise HTTPException(status_code=503, detail="The selected FireMotion provider is not configured") from exc
    except (MotionProviderError, ValueError) as exc:
        if not consumed:
            settle_reservation(identity, reservation_id, success=False, db_path=FIREMIND_USAGE_DB)
        raise HTTPException(status_code=502, detail=str(exc)[:180]) from exc
    except Exception as exc:
        if not consumed:
            settle_reservation(identity, reservation_id, success=False, db_path=FIREMIND_USAGE_DB)
        raise HTTPException(status_code=502, detail="The FireMotion provider could not complete generation") from exc
