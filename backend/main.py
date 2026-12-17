import hmac
import os
from typing import Any

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

LLAMA_SERVER_URL = os.getenv("LLAMA_SERVER_URL", "http://127.0.0.1:8080").rstrip("/")
FIREMIND_API_KEY = os.getenv("FIREMIND_API_KEY", "").strip()
ALLOWED_ORIGINS = [item.strip() for item in os.getenv("FIREMIND_ALLOWED_ORIGINS", "*").split(",") if item.strip()]

app = FastAPI(title="FireMind API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS or ["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


def require_auth(authorization: str | None) -> None:
    # When a key is configured, require it. Never place the server key in the APK.
    if not FIREMIND_API_KEY:
        return
    expected = f"Bearer {FIREMIND_API_KEY}"
    if authorization is None or not hmac.compare_digest(authorization, expected):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


@app.get("/")
async def root() -> dict[str, str]:
    return {"name": "FireMind API", "status": "gateway-online", "model": "Fire 1"}


@app.get("/health")
async def health() -> JSONResponse:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{LLAMA_SERVER_URL}/health")
        model_status = "ready" if response.is_success else "starting"
    except httpx.HTTPError:
        model_status = "unavailable"
    status_code = 200 if model_status == "ready" else 503
    return JSONResponse(
        status_code=status_code,
        content={"gateway": "online", "model_server": model_status},
    )


@app.post("/v1/chat/completions")
async def chat_completions(
    request: Request,
    authorization: str | None = Header(default=None),
) -> JSONResponse:
    require_auth(authorization)

    raw_body = await request.body()
    if len(raw_body) > 1_000_000:
        raise HTTPException(status_code=413, detail="Request is too large")

    try:
        payload: Any = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON body") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("messages"), list):
        raise HTTPException(status_code=400, detail="Expected a messages array")
    if len(payload["messages"]) > 40:
        raise HTTPException(status_code=400, detail="Too many messages in one request")

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=10.0)) as client:
            upstream = await client.post(
                f"{LLAMA_SERVER_URL}/v1/chat/completions",
                json=payload,
                headers={"Content-Type": "application/json"},
            )
    except httpx.TimeoutException as exc:
        raise HTTPException(status_code=504, detail="Model response timed out") from exc
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail="Model server is unavailable") from exc

    try:
        result = upstream.json()
    except ValueError:
        result = {"error": {"message": "Model server returned an invalid response"}}

    return JSONResponse(status_code=upstream.status_code, content=result)
