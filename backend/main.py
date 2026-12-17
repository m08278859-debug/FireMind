import hmac
import os
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from security_core import inspect_assistant_text, inspect_user_text
from model_connector import get_model, list_models

LLAMA_SERVER_URL = os.getenv("LLAMA_SERVER_URL", "http://127.0.0.1:8080").rstrip("/")
FIREMIND_API_KEY = os.getenv("FIREMIND_API_KEY", "").strip()
FIREMIND_ENV = os.getenv("FIREMIND_ENV", "production").strip().lower()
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
async def models(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    require_auth(authorization)
    return list_models()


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
) -> JSONResponse:
    require_auth(authorization)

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
