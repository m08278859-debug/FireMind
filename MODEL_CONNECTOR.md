# FireMind Model Connector — локальный Fire 1

The Android app is a thin client. It does not contain GGUF weights or run Fire 1 inference on the phone. It sends chat requests to the self-hosted FireMind API, which forwards them only to the local llama.cpp container.

## API

- GET /v1/models — returns the locally enabled Fire 1 model.
- POST /v1/chat/completions — accepts only an allowlisted model ID and routes it to the private llama.cpp worker.
- GET /health — checks the local Fire 1 model worker.

The API requires the FireMind API key and a pseudonymous installation ID. No provider API token is accepted or sent to external inference providers.

## Current worker

Only fire-1 is enabled. Its base URL is http://llama:8080 inside the private Docker Compose network. The model downloader fetches the public GGUF from the Fire100/Fire_1 Hugging Face Hub repository into a server-side Docker volume; it is not downloaded to Android.

Hugging Face Hub is used as a model-file host only. It does not execute the model. The downloaded GGUF runs in the operator's own llama.cpp container.

The included Qwen2.5-Coder-0.5B GGUF is a small coding-focused model, not a ChatGPT-scale general model. Verify the exact file hash, provenance and license before redistributing it.

## Remote inference is disabled

The model registry rejects:
- hosted model APIs and remote HTTPS endpoints;
- hosted Hugging Face Inference Providers;
- provider API-key environment variables;
- remote worker addresses, even if they expose llama.cpp.

This prevents accidental metered inference and stops the standard chat route from forwarding prompts to an external model provider. FireMind does not promise that self-hosted server logs, backups or infrastructure cannot access requests; the operator remains responsible for them.

## Security

- Model IDs and endpoint configuration are controlled by the server, not by an app prompt.
- Only a local/private llama.cpp endpoint is accepted.
- The API key and installation ID are checked before inference.
- The original 45 FM01–FM45 filters screen user messages, all client-supplied chat history and the text response.
- Six external safety-model slots remain disabled. No moderation provider is silently called.
- Production inference remains blocked until the responsible adult project operator completes deployment, privacy and security review.

FireMotion is separate from the Fire 1 chat route. It renders a constrained procedural 3D scene on the FireMind backend with Blender; see FIREMOTION_CLOUD.md.
