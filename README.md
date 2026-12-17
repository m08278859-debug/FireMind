# FireMind

FireMind is an Android chat client for the Fire 1 GGUF model and a separately hosted llama.cpp inference server.

## Current state

- Android client source and GitHub Actions APK build workflow are included.
- Docker Compose starts a model downloader, llama.cpp and a FastAPI gateway.
- The APK does not contain model weights; it asks the API for the enabled model catalog (`GET /v1/models`) and sends chat requests with a selected model ID.
- The gateway routes only to operator-allowlisted OpenAI-compatible model endpoints. The default registry enables the local `fire-1` llama.cpp worker; additional hosted-provider routes require explicit server-side configuration.
- Fire 1 currently points at a Qwen2.5-Coder-0.5B GGUF file stored in the user's Hugging Face repository. This is a small coding-focused model, not a newly trained general-purpose model or a ChatGPT-scale system.
- **No inference server is deployed by this repository.**
- **Public inference is disabled in production mode.** The current release gate is deliberately closed.

## Security implemented

- 45 separate deterministic local regex checks (FM01-FM45) are registered and tested.
- Inbound user messages are checked before model inference.
- Model output is checked again before it is returned.
- Request size, number of messages, message length and allowed roles are restricted.
- Per-install request throttling (30 chat requests/minute) is enforced with an atomic SQLite store.
- Quota counters are stored in a persistent Docker volume; only HMAC-derived installation IDs are stored.
- Missing/example API keys fail closed.
- The Android client accepts HTTPS endpoints only and provides local chat deletion.
- Reverse-proxy defaults disable access logs and limit request rate in the prepared Oracle bootstrap.

These 45 rules are transparent heuristic checks, **not** 45 independent ML models or a guarantee of safety. They can miss paraphrases and over-block harmless text.

## Not implemented or deliberately disabled

- Six third-party cloud safety models: disabled. No chat prompts are sent to external moderation providers.
- FireMotion P2P compute v1 is implemented as a brokered worker pool: authenticated volunteer nodes poll for jobs, run Kimodo locally, and return BVH results. The gateway handles rendezvous, leases, quotas and result relay. Direct WebRTC/libp2p transport, DHT discovery, NAT hole-punching and Android worker mode are not implemented yet.
- Public file-upload endpoint: not implemented. A temporary staging primitive exists with cleanup tests, but no file format processor is exposed.
- Text-to-image and text-to-video API routes are implemented through Hugging Face Inference Providers (FLUX.1-schnell and Wan2.2-TI2V-5B defaults). They require a server-side HF token with Inference Providers permission and provider credits; no model weights are placed in the APK.
- Deep reasoning is not connected. Image and video generation reserve/consume their 59-per-installation quotas on successful provider output and refund a reserved slot if the provider fails.
- No production inference host is provisioned.

Third-party safety models and P2P nodes require additional data recipients, processing locations, contracts, retention review and a documented legal basis. They remain off rather than silently disclosing user chats.

## Privacy and legal review

- LEGAL_COMPLIANCE_REVIEW_2026-12.md — current preliminary Russia/EEA/AI Act review, not a lawyer's opinion.
- PRIVACY_COMPLIANCE_DRAFT_RU.md — draft processing notice; placeholders must be completed by the real operator.
- DATA_LIFECYCLE.md — data flow, retention and file staging.
- SECURITY_CORE_STATUS.md — actual safety-rule status.
- QUOTAS_AND_LIMITS.md — quota accounting, retention, installation identity, and current feature availability.
- MODEL_CONNECTOR.md — model catalog API, allowlisted routing, and Hugging Face provider configuration.
- CLOUD_SAFETY_MODELS.md — why third-party validators are disabled.
- P2P_ARCHITECTURE.md — P2P risks and staged design.
- PRE_RELEASE_CHECKLIST.md — release blockers.

The repository is a prototype and is not certified or declared legally compliant. A privacy document does not itself make processing lawful. The adult project owner must verify the operator, countries, providers, legal basis, notifications, contracts, retention and security controls with qualified professionals before a public launch.

## Local/self-hosted test

1. Copy .env.example to .env.
2. Replace the example API key with a unique random secret of at least 32 characters.
3. Ensure MODEL_URL points to the exact public GGUF file, or set HF_TOKEN server-side if needed.
4. Keep FIREMIND_ENV=production for normal operation; inference will remain blocked by the release gate.
5. For a private localhost-only developer test, explicitly set FIREMIND_ENV=development in .env and keep port 8000 bound to 127.0.0.1. Never expose development mode to the internet.
6. Run docker compose up --build.
7. Do not expose port 8000 directly. Any public test requires an adult project owner and completed legal/security review.

The Oracle bootstrap uses production mode, where inference remains blocked until the project passes its release review. Do not change the release flag to bypass legal/security review.

## Third-party model

The upstream Qwen2.5-Coder-0.5B-Instruct-GGUF repository declares Apache 2.0. The exact file in the user's Fire100/Fire_1 repository has not been hash-compared with the upstream artifact; preserve the license and verify provenance before distributing it.


## Quotas and installation identity

The API exposes GET /v1/usage. Its limits are 45 deep-reasoning runs, 59 image generations, and 59 video generations per app installation. Counters do not reset automatically and persist in the named firemind-data Docker volume. The Android app creates a random UUID for each installation and sends it in the X-FireMind-Install-ID header. The server stores only an HMAC-derived pseudonymous value, not the raw UUID.

This is per-installation accounting, not verified per-person accounting. Reinstalling the app, clearing its data, or modifying a client can create a new installation identity. Stronger per-person enforcement would require an account or another verified identity, which this no-registration prototype does not have. The installation identifier is still a pseudonymous online identifier and must be disclosed in the privacy notice.

The quota reservation helpers are ready for generation services to reserve a slot before work and commit or refund it after completion. Deep reasoning and image/video generation are not connected in this build. Their displayed remaining counts therefore do not decrease yet. Do not market these features as available until their providers, server endpoints, abuse controls, and tests are completed.


## Image and video generation

The backend exposes POST /v1/generations/image and POST /v1/generations/video. Both accept a JSON body containing a prompt and return the generated file as base64 in the response. The default image route uses black-forest-labs/FLUX.1-schnell through fal-ai. The default video route uses Wan-AI/Wan2.2-TI2V-5B through fal-ai. These defaults are configurable with HF_IMAGE_MODEL, HF_IMAGE_PROVIDER, HF_VIDEO_MODEL, and HF_VIDEO_PROVIDER.

Set a fine-grained HF_TOKEN only on the server, with Hugging Face's "Make calls to Inference Providers" permission. Never include it in the Android APK or repository. Provider use consumes credits. Hugging Face currently lists no monthly Inference Providers credits for free accounts, so the responsible adult project operator must check available credits and set a spending cap before enabling it. The app must not be used to configure billing or purchase credits by a minor.

The media prompts are sent to the selected external inference provider. Generated media is returned from memory and not stored by the FireMind gateway. Provider infrastructure may process requests under its own terms. The gateway applies local prompt screening, but this is not a guarantee that every generated image or video is safe. The production release gate remains closed until the responsible adult completes the security/privacy review. This repository does not activate that gate automatically.


## On-device animation editor

The Android app has a separate Animation entry point. Its Blockbench editor bundle is built from its upstream tag v5.2.4 in the Android CI workflow and packaged under android/app/src/main/assets/blockbench/. The Android WebView loads that bundle from the app's local assets origin, so the editor itself does not require a remote editor server at runtime. External web requests from the editor are blocked by the embedded WebView.

Blockbench is distributed as a separate, unmodified GPL-3.0-or-later component. The APK includes its license and build notice; the corresponding upstream source is available at https://github.com/JannisX11/blockbench/tree/v5.2.4. This integration is an editor foundation, not an AI animation generator. Model-generation and motion-generation runtimes are separate future work and must be validated on the target Android device.


## Legacy local image-generation experiment

The repository retains an experimental local text-to-image screen based on stable-diffusion.cpp and DreamShaper. That path downloads model weights to the phone and is not launched from the current Animation Studio hub. The main app's image/video generation buttons use the configured server provider instead. The local code is retained for development and must not be presented as the default no-download workflow.

## Legacy local motion prototype

The earlier SprongMotion-14M Android prototype and its native runtime remain in the repository for reference. It downloads a model file onto the phone and is no longer launched from the current Animation Studio hub.

## FireMotion P2P animation studio

The current Animation Studio routes motion generation to the FireMind P2P compute pool. The Android app does not download the motion model weights.

- First supported worker capability: official NVIDIA Kimodo-SOMA-RP-v1.2, invoked through its local `kimodo_gen` CLI.
- The worker outputs a BVH skeleton animation. The Android app verifies the result's SHA-256 hash and offers the BVH file for saving.
- A volunteer worker runs inference on its own computer. NVIDIA's current Kimodo documentation states that full GPU generation uses about 17 GB VRAM; its CPU text-encoder option reduces text-encoder VRAM use but does not make the entire model lightweight.
- Blender can import BVH with its BVH importer. Retargeting to a user character remains a separate step. Blockbench remains an editor, but native BVH import is not implemented.
- Uthana, Wan video, automatic 2D animation, direct SFM export, and automatic arbitrary-rig retargeting are not part of this P2P v1 worker.

### P2P setup and API

- Server switch: `FIREMIND_P2P_ENABLED=0` by default.
- Server-only worker enrollment secret: `FIREMIND_P2P_ENROLLMENT_TOKEN`.
- Separate server-only admin secret: `FIREMIND_P2P_ADMIN_TOKEN`.
- Server-only worker token pepper: `FIREMIND_P2P_TOKEN_PEPPER`.
- Worker setup guide: `worker/README.md`.
- `GET /v1/animation/models` lists the Kimodo P2P capability and whether a compatible worker is online.
- `POST /v1/animation/generate` creates a queued job; `GET /v1/animation/jobs/{job_id}` returns its status and result to the requesting installation only.
- Worker endpoints under `/v1/p2p/workers` handle enrollment, heartbeats, job leases, and result upload.

The P2P v1 transport is brokered: task inputs and result files pass through the FireMind coordinator. Inference itself runs on volunteer peers. Direct WebRTC/libp2p data channels, DHT discovery, NAT hole-punching, and Android phone-as-worker mode remain future work.

### Privacy and production gate

A worker operator can technically see prompts processed by that worker; the coordinator also receives job inputs and generated outputs. HTTPS protects network transport, but there is no end-to-end encryption from the requesting phone through to the worker in v1. Connect only trusted nodes and do not send private or identifying prompts to unknown peers.

The production inference gate remains closed pending the responsible project operator's review of worker trust, processing locations, security, retention, privacy notices, deployment and data-protection requirements. Enabling the P2P switch alone does not open the production gate. See `P2P_ARCHITECTURE.md` and `worker/README.md`.

## Android support

The native experimental runtimes use POSIX spawn support from Android API 28; the Android app requires Android 9 (API 28) or later. FireMotion P2P requires an HTTPS FireMind API endpoint and at least one trusted compatible volunteer worker online. Motion model weights are fetched to the worker machine by the official Kimodo runtime, not to the phone.
