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

## Fire 1 and FireMotion

- **Fire 1** is the universal text/coding assistant. It routes to the operator's own llama.cpp worker; the included Qwen2.5-Coder-0.5B model is small and coding-focused.
- **FireMotion** is a separate creator-animation studio. The Android app sends prompts to the FireMind backend; Blender renders on that server, not on the phone and not on other users' devices.
- The previous paid Replicate Kimodo/Uthana and Hugging Face Inference Providers video integrations have been removed from the current runtime.
- FireMotion produces a constrained procedural 3D mascot scene with fixed safe gestures, camera movement, stage lighting and title graphics. It exports MP4 or a ZIP containing MP4, an editable Blender project and storyboard.
- This is not a generative AI animator or a professional animation replacement. It does not create custom realistic characters, facial acting/lip-sync, voice, music, physics, arbitrary environments or SFM projects.
- No per-request AI-provider credits are used. The server still consumes CPU, memory, electricity and hosting resources.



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

- Six third-party cloud safety models: disabled. No chat prompts are silently forwarded to additional moderation providers.
- P2P discovery and distributed inference: not implemented and not part of the current single-server design.
- Public file-upload endpoint: not implemented. FireMotion does not accept user media or user scripts.
- Standalone image generation and arbitrary video-provider generation: disabled. All metered image/video inference adapters and their credentials have been removed.
- FireMotion's restricted renderer is available only when Blender and ffprobe exist on the backend, the request passes FM01–FM45 and age-appropriate filters, and the production release gate is open. The renderer uses built-in safe presets only and validates the MP4 container after rendering.
- Deep reasoning is not connected. Image/video quota counters remain visible for compatibility but those services are not active.
- No production inference host is provisioned. The repository is a self-hosted prototype, not a free hosted server.

The 45 rules are deterministic heuristic checks, not 45 independent ML models or a guarantee of safety. They can miss paraphrases and over-block harmless text. FireMotion's restricted asset path reduces risk by not accepting arbitrary visual assets; it is not a general-purpose visual moderation model.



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
2. Replace the example API key and HMAC pepper with unique random secrets of at least 32 characters.
3. Keep MODEL_URL pointed at the public Fire 1 GGUF in Hugging Face; HF_TOKEN is not required for this public model.
4. Keep FIREMIND_ENV=production for normal operation; inference remains disabled by the release gate until an adult operator completes review.
5. For a private localhost-only developer test, set FIREMIND_ENV=development and keep port 8000 bound to 127.0.0.1. Never expose development mode to the internet.
6. Run docker compose up --build. The backend image installs Blender, ffmpeg and ffprobe for FireMotion.
7. Do not expose port 8000 directly. Any public test requires an adult project owner and completed privacy/security review.

FireMotion is free of paid inference APIs but still needs a server with CPU/RAM. GitHub does not provide a production inference host.



## Third-party model

The upstream Qwen2.5-Coder-0.5B-Instruct-GGUF repository declares Apache 2.0. The exact file in the user's Fire100/Fire_1 repository has not been hash-compared with the upstream artifact; preserve the license and verify provenance before distributing it.


## Quotas and installation identity

The API exposes GET /v1/usage. Its limits are 45 deep-reasoning runs, 59 image generations, and 59 video generations per app installation. Counters do not reset automatically and persist in the named firemind-data Docker volume. The Android app creates a random UUID for each installation and sends it in the X-FireMind-Install-ID header. The server stores only an HMAC-derived pseudonymous value, not the raw UUID.

This is per-installation accounting, not verified per-person accounting. Reinstalling the app, clearing its data, or modifying a client can create a new installation identity. Stronger per-person enforcement would require an account or another verified identity, which this no-registration prototype does not have. The installation identifier is still a pseudonymous online identifier and must be disclosed in the privacy notice.

The quota reservation helpers are ready for generation services to reserve a slot before work and commit or refund it after completion. Deep reasoning and image/video generation are not connected in this build. Their displayed remaining counts therefore do not decrease yet. Do not market these features as available until their providers, server endpoints, abuse controls, and tests are completed.


## Image and standalone video generation

The former Hugging Face Inference Providers image/video integrations were removed. The retained API endpoints fail closed and do not call a paid provider. The current FireMotion MP4 is rendered by Blender using built-in procedural scenes; it is not text-to-video AI.

No HF_TOKEN, Replicate token, provider account, per-request credit or billing setup is used by FireMotion. The self-hosted backend still has normal infrastructure costs.



## On-device animation editor

The Android app has a separate Animation entry point. Its Blockbench editor bundle is built from its upstream tag v5.2.4 in the Android CI workflow and packaged under android/app/src/main/assets/blockbench/. The Android WebView loads that bundle from the app's local assets origin, so the editor itself does not require a remote editor server at runtime. External web requests from the editor are blocked by the embedded WebView.

Blockbench is distributed as a separate, unmodified GPL-3.0-or-later component. The APK includes its license and build notice; the corresponding upstream source is available at https://github.com/JannisX11/blockbench/tree/v5.2.4. This integration is an editor foundation, not an AI animation generator. Model-generation and motion-generation runtimes are separate future work and must be validated on the target Android device.


## Legacy local image-generation experiment

The repository retains an experimental local text-to-image screen based on stable-diffusion.cpp and DreamShaper. That path downloads model weights to the phone and is not launched from the current Animation Studio hub. The main app's image/video generation buttons use the configured server provider instead. The local code is retained for development and must not be presented as the default no-download workflow.

## Legacy local motion prototype

The repository also retains the earlier SprongMotion-14M Android prototype and its native runtime. It downloads a 33.3 MB model file and is no longer launched from the current Animation Studio hub. The current hub routes users to Cloud FireMotion instead.

## Self-hosted FireMotion 3D Studio

The Animation Studio now presents one FireMotion entry. The backend automatically uses its local Blender renderer; there are no individual provider model choices.

- Output: MP4 at 1280×720 and 24 fps, 2–8 seconds.
- Project ZIP: includes the MP4, an editable Blender scene and storyboard JSON.
- Built-in scenes: studio, gaming, podcast, stage and outdoor.
- Built-in neutral actions: presenting, greeting/waving, walking, dancing, nodding, turning and clapping. Up to four recognized actions can be sequenced.
- Safety: FM01–FM45 plus age-appropriate checks, a restricted scene/action allowlist, no uploads or arbitrary scripts, ffprobe validation, bounded files and temporary-file cleanup.
- Blender runs in the backend container. The Android phone is only the prompt/download interface.
- The current renderer uses one stylized mascot and fixed assets. It is not generative AI and does not provide detailed custom character creation, facial acting, lip-sync, voice/music, complex interactions or professional editing. Use the included Blender project for further manual work.
- Blockbench is still an optional editor; it is not the FireMotion render engine. Direct Source Filmmaker export is not supported.

The former hosted integrations for Kimodo, Uthana and Wan were retired. No Replicate or Hugging Face inference credentials are accepted or needed. See FIREMOTION_CLOUD.md and MODEL_CREDITS.md.



## Android support

The native experimental runtimes use POSIX spawn support from Android API 28; the Android app requires Android 9 (API 28) or later. Cloud FireMotion requires an HTTPS FireMind API endpoint and network access. No motion model weights are downloaded to the phone in the current Animation Studio flow.


## Shared model safety update

The shared backend/safety_pipeline.py is used by Fire 1 and FireMotion. All user chat input, client-supplied chat history and Fire 1 text output are checked by the 45 deterministic FM01–FM45 rules plus supplemental age-appropriate restrictions.

FireMotion prompts pass through the same shared checks. Its output path is deliberately constrained to built-in scene assets and fixed neutral actions; it does not accept imported images, videos, arbitrary models, scripts or user-supplied on-screen text. After rendering, ffprobe verifies codec, dimensions, frame rate, duration and file bounds. This restricted generator path is not a general visual moderation model and does not make arbitrary third-party visual files safe.

Standalone image and hosted video generation remain disabled. The production inference gate remains closed pending deployment, privacy and security review. See SHARED_SAFETY_PIPELINE.md.


