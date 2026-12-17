# FireMind

FireMind is an Android chat client for the Fire 1 GGUF model, plus a small HTTP gateway for a separately hosted llama.cpp inference server.

## Current state (prototype)

- Android client source and GitHub Actions APK build workflow are included.
- Docker Compose starts a model downloader, llama.cpp and an API gateway.
- The model file is fetched from the Hugging Face repository configured in docker-compose.yml.
- The APK does not contain model weights. This avoids a large model download to each phone, but the chat needs internet access to a configured inference host.
- This is an integration scaffold, not a newly trained foundation model. Fire 1 currently points at the Qwen2.5-Coder-0.5B GGUF supplied in the Hugging Face repository.
- **No inference server is deployed by this repository.** The app cannot generate real model answers until an eligible host is configured and the model server passes its health check.
- The current model is small and coding-focused. It is not equivalent to ChatGPT and can produce incorrect or incomplete answers.

## Security changes in this revision

- Gateway inference requests fail closed when a sufficiently long non-example API key is not configured.
- The gateway accepts plain user/assistant text only; client-supplied system/developer roles and tool calls are rejected.
- Request size, message count and per-message text length are limited.
- The gateway does not persist conversation content and adds no-store response headers.
- CORS is disabled by default; exact origins must be configured for browser clients.
- A basic pre-inference topic/secret gate is included. It is **not** the complete 45-filter / 6-model security system.

## Privacy and legal readiness

Read these documents before any public test:
- PRIVACY_COMPLIANCE_DRAFT_RU.md — processing map and legal-review draft, not a publish-ready privacy policy.
- DATA_LIFECYCLE.md — current retention behavior and future attachment safeguards.
- SECURITY_CORE_STATUS.md — implemented vs. planned security checks.
- P2P_ARCHITECTURE.md — P2P design and privacy limitations; P2P is not implemented.
- PRE_RELEASE_CHECKLIST.md — items that must be completed before public release.

**The repository is a prototype and is not certified or declared legally compliant.** A privacy document alone does not make processing lawful. The project owner must verify applicable laws, operator identity, hosting geography, lawful basis, notices, contracts, retention and security controls with a qualified adult and legal professional.

## Android APK

Open the android/ directory in Android Studio, or download the FireMind-debug-apk artifact from GitHub Actions.

In the app, enter the HTTPS address of an already deployed API server and the API key. The server API key must not be built into the APK or shared by all public users. The current manual key field is suitable only for controlled testing.

## Local / self-hosted test

Requirements: Docker Engine and Docker Compose, plus a machine with enough RAM for the GGUF model and inference context.

1. Copy .env.example to .env.
2. Replace the example API key with a unique random value of at least 32 characters. The example placeholder is rejected.
3. Ensure MODEL_URL points to the exact public GGUF file, or set HF_TOKEN in the server-side .env if access is restricted.
4. Run docker compose up --build.
5. Put the gateway behind a trusted HTTPS reverse proxy. The Docker host port is bound to localhost.

Do not expose port 8000 directly to the internet. Configure proxy rate limits and disable request-body/header logging.

## Important limitations

- The 45-filter / 6-model FireMind Security Core is **not implemented**.
- P2P discovery and distributed inference are **not implemented**.
- No cloud inference host is provisioned by this repository.
- There is no account system, chat database, file-upload endpoint, image/video generation, or admin analytics panel.
- Production mode deliberately returns HTTP 503 for inference until the complete security core, privacy review and deployment audit are actually finished. The Oracle bootstrap sets production mode.
- The current API key is a shared bearer secret for a controlled test, not a safe production identity system for a public mobile app.
- A model host must see the prompt in a form the model can compute on. HTTPS does not hide prompts from the operator of that compute host.
- Legal obligations depend on the operator, users, processing purposes, countries and hosting providers. Do not launch publicly based only on the draft documents.

## Project layout

- android/: Android app source.
- backend/: FastAPI gateway and baseline policy gate.
- docker-compose.yml: model download, llama.cpp and gateway.
- infra/oracle/: Oracle bootstrap and deployment notes.
- .github/workflows/android.yml: debug APK build.
