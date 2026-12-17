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

- **Fire 1** is the universal text/coding assistant.
- **FireMotion** is a separate animation studio with one user-facing entry. It automatically chooses an internal 3D motion or video engine according to the requested export format; the user does not select provider models.
- The 3D motion path uses Kimodo by default. Paid Uthana auto-routing requires two explicit server-operator switches. MP4 requests use the configured hosted video renderer.
- The FireMotion screen adds director-style prompt guidance and sequential motion-segment timing. The current model adapters produce short skeletal motion or video clips, not complete edited films.
- Generated visual files remain blocked until an independently validated visual moderation stage can inspect images, video frames, and 3D assets. The router cannot bypass this gate.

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
- Image/video provider adapters exist, but all generated-media routes fail closed because FireMind does not yet have a validated visual moderation model. Prompts are screened, but generated pixels and frames are not independently reviewed; no image/video bytes are returned until that gap is closed.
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

The backend contains POST /v1/generations/image and POST /v1/generations/video routes and provider adapters. At present, both routes return HTTP 503 before calling a provider because generated visual output is not independently safety-reviewed. Do not treat the provider's own moderation, MIME type, or file signature as a visual safety review.

Set a fine-grained HF_TOKEN only on the server, with Hugging Face's "Make calls to Inference Providers" permission. Never include it in the Android APK or repository. Provider use consumes credits. Hugging Face currently lists no monthly Inference Providers credits for free accounts, so the responsible adult project operator must check available credits and set a spending cap before enabling it. The app must not be used to configure billing or purchase credits by a minor.

The media prompts are sent to the selected external inference provider. Generated media is returned from memory and not stored by the FireMind gateway. Provider infrastructure may process requests under its own terms. The gateway applies local prompt screening, but this is not a guarantee that every generated image or video is safe. The production release gate remains closed until the responsible adult completes the security/privacy review. This repository does not activate that gate automatically.


## On-device animation editor

The Android app has a separate Animation entry point. Its Blockbench editor bundle is built from its upstream tag v5.2.4 in the Android CI workflow and packaged under android/app/src/main/assets/blockbench/. The Android WebView loads that bundle from the app's local assets origin, so the editor itself does not require a remote editor server at runtime. External web requests from the editor are blocked by the embedded WebView.

Blockbench is distributed as a separate, unmodified GPL-3.0-or-later component. The APK includes its license and build notice; the corresponding upstream source is available at https://github.com/JannisX11/blockbench/tree/v5.2.4. This integration is an editor foundation, not an AI animation generator. Model-generation and motion-generation runtimes are separate future work and must be validated on the target Android device.


## Legacy local image-generation experiment

The repository retains an experimental local text-to-image screen based on stable-diffusion.cpp and DreamShaper. That path downloads model weights to the phone and is not launched from the current Animation Studio hub. The main app's image/video generation buttons use the configured server provider instead. The local code is retained for development and must not be presented as the default no-download workflow.

## Legacy local motion prototype

The repository also retains the earlier SprongMotion-14M Android prototype and its native runtime. It downloads a 33.3 MB model file and is no longer launched from the current Animation Studio hub. The current hub routes users to Cloud FireMotion instead.

## Cloud FireMotion

The current Animation Studio hub opens a separate cloud module. Its model weights are not downloaded to Android.

- Kimodo text-to-motion is hosted through Replicate and returns animated 3D skeletal motion as GLB or BVH.
- Uthana Diffusion v2 is an optional paid Replicate model that returns a rigged biped animation as GLB or FBX. It is disabled by default and requires an explicit server-operator setting; the model provider lists per-output pricing, which must be reviewed by the adult operator before any enablement.
- Wan 2.2 uses the existing Hugging Face Inference Providers video route and returns MP4. MP4 is a rendered clip, not editable 3D keyframes.
- Blender can import GLB/BVH for review and retargeting. The result still needs a suitable target rig and manual animation cleanup.
- Blockbench remains bundled as an editor; compatible files must be imported manually. Arbitrary rig retargeting is not implemented.
- Direct Source Filmmaker project export is not implemented.

The Kimodo deployment is an unofficial community deployment of NVIDIA Kimodo, not an official NVIDIA-operated service. It generates skeletal motion, not finished characters, facial acting, or complete scenes. Uthana Diffusion v2 is an optional paid model that outputs a rigged biped clip; it still does not generate facial animation or scene physics. Neither model guarantees professional quality on every prompt. Production polish still requires rig validation, retargeting, contact correction, timing, arcs, staging, and animator review.

Server-only configuration:
- `REPLICATE_API_TOKEN` enables Kimodo.
- `FIREMOTION_UTHANA_ENABLED=1` explicitly enables the optional paid Uthana model; it defaults to `0`.
- `HF_TOKEN` enables the existing Wan video route.
- Provider requests may consume credits. Only the responsible adult project operator should manage provider accounts, credits, and server secrets. Tokens must never be embedded in the APK or committed to Git.

FireMotion API routes:
- `GET /v1/animation/models`
- `POST /v1/animation/generate`

The API enforces installation quotas, request rate limits, output size checks, provider download URL restrictions, and local prompt screening. The gateway returns generated bytes without persisting them itself; the external provider may process requests under its own terms. The production inference gate remains closed pending privacy, security, provider-terms, and deployment review. See `FIREMOTION_CLOUD.md` and `MODEL_CREDITS.md`.

## Android support

The native experimental runtimes use POSIX spawn support from Android API 28; the Android app requires Android 9 (API 28) or later. Cloud FireMotion requires an HTTPS FireMind API endpoint and network access. No motion model weights are downloaded to the phone in the current Animation Studio flow.


## Shared model safety update

The shared backend/safety_pipeline.py is used by the universal text model, both 3D motion models (Kimodo and Uthana), Wan video and image prompts. It applies the original FM01–FM45 filters plus additional age-appropriate restrictions. The universal model's generated text is checked again before it is returned.

Generated image, video and 3D animation files remain fail-closed. Prompt screening cannot verify actual frames, textures or embedded media, and there is no validated visual moderation model integrated yet. The public release gate remains closed; generation endpoints do not return unreviewed media, even in development mode. See SHARED_SAFETY_PIPELINE.md.
