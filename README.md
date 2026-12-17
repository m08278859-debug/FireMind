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
- P2P discovery and distributed inference: not implemented. The model connector can route to manually configured private workers, but there is no peer discovery, worker authentication or NAT traversal.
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


## On-device Animation Studio image generation

The Animation Studio now includes a local text-to-image pipeline based on the MIT-licensed stable-diffusion.cpp C API. The Android workflow builds its native CPU runtime for arm64 and packages the native libraries in the APK. This image-generation feature does not send prompts or generated images to a server.

The first downloadable model is DreamShaper 8 LCM GGUF Q4_0 (1.63 GB) plus the small TAESD decoder (4.9 MB). The user starts the download over Wi-Fi; weights are stored in the app-specific files folder and are not bundled into the APK. Once downloaded, image generation runs locally and can be used without a network connection. Initial settings are 512×512 and six LCM steps. On a low-power phone, generation can be slow and available memory may limit operation.

This milestone creates still images for character concepts, backgrounds and texture references. It is not yet a video-animation, 2D-frame animation, automatic rigging, 3D-motion or full-film generator. Blockbench remains the integrated 3D editor.


## Local FireMotion model

FireMotion is a separate selectable model inside Animation Studio, independent of Fire 1. It uses SprongMotion-14M v1.0 Q8_0 for text-to-human-skeleton motion generation. The app downloads its 33.3 MB GGUF file on request over Wi-Fi and checks the published SHA-256 before enabling generation. The model and C11 runtime are then used locally on ARM64; no server or P2P worker is involved.

FireMotion generates 22-joint human motion at 20 FPS for clips of 0.5–10 seconds. It previews a skeleton on the phone and exports BVH at 20 FPS, or Bedrock animation JSON for import into the bundled Blockbench editor. When Blockbench is opened from FireMotion, FireMind creates a simple editable cube mannequin with 22 named bones when those bones are absent, then imports the clip into the animation timeline. This is a starter rig, not a finished production character; users can replace the cubes with a designed character whose rig uses matching bone names.

FireMotion is not an image-to-video model or a full 2D/3D film generator. It does not create characters, materials, facial expressions, fingers, sound or a complete scene. Model generation results can be imperfect. The model is third-party pretrained software, not a newly trained FireMind foundation model. See MODEL_CREDITS.md for the model/runtime provenance and licenses.

## Android support

The native image runtime uses POSIX spawn support from Android API 28; the Android app now requires Android 9 (API 28) or later. Model downloads require Wi-Fi; after model download the FireMotion model itself works offline.
