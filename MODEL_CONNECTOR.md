# FireMind Model Connector

The Android app is a thin client: it downloads neither GGUF weights nor provider models. It asks the FireMind API for an allowlisted model catalog and sends a selected model ID with each chat request.

## API

- `GET /v1/models` — returns the local models in `backend/model_routes.json` plus the current chat-model catalog returned by Hugging Face when server-side catalog access is configured.
- `POST /v1/chat/completions` — accepts the selected `model` ID and routes the request to that model's OpenAI-compatible endpoint.
- `GET /health` — checks the default model when its provider exposes a health path.

All three model operations use the FireMind API key. Unknown model IDs are rejected. The app cannot submit an arbitrary URL or choose a provider secret.

## Current default

`fire-1` remains the default local model. Its worker is the local llama.cpp container at `http://llama:8080`. The Compose downloader obtains the GGUF from the user's Hugging Face Hub repository and stores it in the server-side Docker volume. It is not downloaded to Android.

The Hugging Face Hub is storage; it does not automatically execute every file in a repository. The custom `Fire100/Fire_1` GGUF therefore needs a running llama.cpp worker (or another compatible compute worker).


## Dynamic Hugging Face chat catalog

When `HF_CHAT_CATALOG_ENABLED=true` and the server has an `HF_TOKEN`, FireMind requests `GET https://router.huggingface.co/v1/models` and adds the chat models actually listed by that router to `GET /v1/models`. The app sees them with IDs prefixed by `hf:`, for example `hf:organization/model-name`. Selecting one routes the request to the fixed HTTPS Hugging Face router.

The dynamic route is allowlisted: FireMind accepts only IDs returned by the router catalog. It does not accept a URL, IP address, provider endpoint, or arbitrary model ID from the Android client. The catalog is cached for five minutes and refreshed on demand. If the token is absent, the catalog is disabled, or the router cannot be reached, Fire 1 remains available and the last known catalog is retained briefly during a transient outage.

The token is kept in the gateway's server environment and is never returned in the model catalog or sent to Android. Hugging Face's router selects an inference provider; the model repository itself is not a running server and does not have a dedicated model IP address. Provider requests may send prompts outside the FireMind host and may consume credits. This integration is not free/unlimited compute and does not yet create a P2P worker network.

## Add another local/P2P worker later

A worker must expose an OpenAI-compatible `/v1/chat/completions` endpoint. Add a route entry to `backend/model_routes.json`, for example:

```json
{
  "id": "fire-1-secondary",
  "display_name": "Fire 1 — worker 2",
  "provider": "llama.cpp",
  "base_url": "http://firemind-worker-2.internal:8080",
  "upstream_model": "fire-1",
  "enabled": true,
  "health_path": "/health"
}
```

The example hostname represents a private worker service and is not provisioned by this repository. Add the worker to the trusted private network, verify its owner and runtime, then restart the gateway. The current project does **not** implement P2P peer discovery, node authentication, NAT traversal, or automatic worker membership; adding an endpoint manually is not P2P.

## Optional Hugging Face Inference Providers route

Hugging Face documents an OpenAI-compatible router at `https://router.huggingface.co/v1`. A separately supported hosted model can be added like this:

```json
{
  "id": "hf-hosted-model",
  "display_name": "Hosted model",
  "provider": "huggingface-inference",
  "base_url": "https://router.huggingface.co",
  "upstream_model": "provider-supported/organization/model",
  "api_key_env": "HF_TOKEN",
  "enabled": true,
  "health_path": null
}
```

Set `HF_TOKEN` only in the server's private environment. Never put it in the Android app or commit it to GitHub. Replace the example model ID with a model that Hugging Face Inference Providers currently supports. A model file merely stored in `Fire100/Fire_1` is not automatically eligible for this hosted router.

**Privacy and cost warning:** this route sends the prompt outside the FireMind host to Hugging Face and its selected inference provider. Their processing terms and retention controls apply. Provider availability, quotas and possible charges vary; this is not unlimited free compute. Do not enable it for private user conversations until the data flow has been reviewed and clearly disclosed.

## Security and release state

- Model IDs are read from server-owned configuration; no caller-controlled endpoint URLs are accepted.
- Public remote providers require HTTPS. Local HTTP is only accepted for named private services used by the Compose network.
- Provider API keys are read from server environment variables and are not returned by `/v1/models`.
- Existing 45 local screening rules still run before inference and on the model response.
- The six external safety-model checks remain disabled; they are not silently called.
- Production inference remains closed by the existing release gate until the independent security, privacy and legal review is complete.

The connector is implemented, but no public inference host is deployed, no P2P network is active, and only the local `fire-1` route is enabled by default.
