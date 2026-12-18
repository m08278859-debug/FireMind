# FireMind

FireMind is an Android chat client for the Fire 1 GGUF model and a separately hosted llama.cpp inference server.

## Current state

- Android client source and GitHub Actions APK build workflow are included.
- Docker Compose starts a model downloader, llama.cpp and a FastAPI gateway.
- The APK does not contain model weights; it asks the API for the enabled model catalog (`GET /v1/models`) and sends chat requests with a selected model ID.
- The gateway routes only to the local `fire-1` llama.cpp container in the same Docker Compose stack. Remote workers and hosted inference providers are rejected by the model registry.
- Fire 1 currently points at a Qwen2.5-Coder-0.5B GGUF file stored in the user's Hugging Face repository. This is a small coding-focused model, not a newly trained general-purpose model or a ChatGPT-scale system.
- **No inference server is deployed by this repository.**
- **Public inference is disabled in production mode.** The current release gate is deliberately closed.

## Fire 1 and FireMotion

- **Fire 1** is the universal text/coding assistant. It routes to the operator's own llama.cpp worker; the included Qwen2.5-Coder-0.5B model is small and coding-focused.
- **FireMotion** is a separate creator-animation studio. The Android app sends prompts to the FireMind backend; SprongMotion generates body motion on the server CPU, then Blender retargets the motion, builds the scene and renders it. Model weights stay on the server, not the phone or other users' devices.
- The previous paid Replicate Kimodo/Uthana and Hugging Face Inference Providers video integrations have been removed from the current runtime.
- FireMotion runs on the FireMind server. Android does not download model weights; it submits a background job and streams the completed file directly into the user's selected storage. The mixed AI-motion + procedural Blender renderer supports up to 1 hour of final video and a 30-hour generation deadline. SprongMotion is a 22-joint body-motion model, not a full text-to-video generator; fingers and precise object contact are not supported.
- The renderer parses plain-text screenplays (up to 8000 characters) into authored beats and shot cuts. SprongMotion generates supported body-motion blocks, Blender retargets them to the rig, builds built-in forest/city/lab/village/cave/space scenes, props, cameras and dialogue captions, then renders the MP4. Full generative video, finger motion, accurate object contact, voice/music and audio lip-sync are not implemented; generated takes can need cleanup.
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
- Public media/model upload endpoint: not implemented. FireMotion accepts bounded plain-text screenplay input only; it does not accept uploaded media or executable user/Blender scripts.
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
- MODEL_CONNECTOR.md — local-only Fire 1 model catalog and llama.cpp routing.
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

FireMotion is free of paid inference APIs but still needs a server with CPU/RAM and enough disk for large renders. Jobs are queued on the server, videos are limited to 1 hour, and a job may run for up to 30 hours. Results are stored in /data/firemotion for 7 days and downloaded via a streaming endpoint.



## Third-party model

The upstream Qwen2.5-Coder-0.5B-Instruct-GGUF repository declares Apache 2.0. The exact file in the user's Fire100/Fire_1 repository has not been hash-compared with the upstream artifact; preserve the license and verify provenance before distributing it.


## Quotas and installation identity

The API exposes GET /v1/usage. The current per-installation limits include 45 deep-reasoning slots (feature not implemented), 59 legacy image slots (generation disabled), 59 legacy video slots (generation disabled), and 20 FireMotion render jobs. FireMotion's limit is a local CPU/render protection, not paid credits. Counters do not reset automatically and persist in the named firemind-data Docker volume.

The Android app creates a random UUID for each installation and sends it in the X-FireMind-Install-ID header. The server stores only an HMAC-derived pseudonymous value, not the raw UUID. This is per-installation accounting, not verified per-person accounting. Reinstalling the app, clearing its data, or modifying a client can create a new identity. The installation identifier is still a pseudonymous online identifier and must be disclosed in the privacy notice.



## Image and standalone video generation

The former Hugging Face Inference Providers image/video integrations were removed. The retained API endpoints fail closed and do not call a paid provider. The current FireMotion MP4 is rendered by Blender using built-in procedural scenes; it is not text-to-video AI.

No HF_TOKEN, Replicate token, provider account, per-request credit or billing setup is used by FireMotion. The self-hosted backend still has normal infrastructure costs.



## On-device animation editor

The Android app has a separate Animation entry point. Its Blockbench editor bundle is built from its upstream tag v5.2.4 in the Android CI workflow and packaged under android/app/src/main/assets/blockbench/. The Android WebView loads that bundle from the app's local assets origin, so the editor itself does not require a remote editor server at runtime. External web requests from the editor are blocked by the embedded WebView.

Blockbench is distributed as a separate, unmodified GPL-3.0-or-later component. The APK includes its license and build notice; the corresponding upstream source is available at https://github.com/JannisX11/blockbench/tree/v5.2.4. This integration is an editor foundation, not an AI animation generator. The separate FireMotion service uses the server-side SprongMotion-14M CPU motion model, retargets its body motion in Blender, and can export an editable Blender project ZIP with a native animated Blockbench `.bbmodel`.


## Self-hosted FireMotion 3D Studio

The Animation Studio now presents one FireMotion entry. The backend automatically uses its local Blender renderer; there are no individual provider model choices.

- Output: MP4 at 1280×720 and 24 fps, up to 1 hour; each queued server job has a 30-hour deadline and a 4 GiB result cap.
- Scenario editor: up to 8000 characters of plain text, split into up to 24 shots with scene headings, action descriptions and dialogue.
- The shot planner chooses per-scene action, environment, expression and camera framing. Blender uses timeline camera markers for cuts, procedural forest/city/lab/village/cave/space dressing and subtitle captions.
- Built-in actions include walking, running, jumping, waving, pointing, dancing, clapping, reacting, turning, looking and presenting.
- Project ZIP: includes MP4, an editable Blender scene with the complete rig and scene timeline, a native animated Blockbench `.bbmodel` with an editable 11-bone voxel rig and sampled keyframes (up to 60 seconds at 12 fps), a static OBJ/MTL mesh copy, and storyboard JSON.
- Blockbench and Blender serve different roles: use the native `.bbmodel` to edit the character rig and movement in Blockbench; use the `.blend` file for the full-quality mesh, environments, props, cameras, lighting and complete timeline.
- SprongMotion-14M is a CPU body-motion model, not an image or text-to-video generator. Its 33.3 MB weights and native runtime stay on the FireMind server; the Android app downloads only the finished MP4 or project archive.
- Safety: FM01–FM45 plus age-appropriate checks, a restricted asset/action allowlist, no uploads or executable scripts, ffprobe validation, a persistent authenticated job queue, streaming downloads and temporary-workspace cleanup. Finished files are retained for 7 days.
- Blender runs in the backend container. The Android phone is only the screenplay/job/download interface.
- The current renderer still uses one stylized mascot and fixed procedural assets. It is not generative video AI and does not yet match professional creator animation quality. It now creates a per-script storyboard, multiple virtual-camera cuts, basic scene dressing, simple expressions and dialogue captions. Full custom characters, a cast of independently acting characters, high-detail environments, voice/music, audio-synced lip-sync, advanced physics and professional editing are not implemented. Use the included Blender project for further manual work.
- Blockbench is still an optional editor; it is not the FireMotion render engine. Direct Source Filmmaker export is not supported.

The former hosted integrations for Kimodo, Uthana and Wan were retired. No Replicate or Hugging Face inference credentials are accepted or needed. See FIREMOTION_CLOUD.md and MODEL_CREDITS.md.



## Android support

The Android app requires Android 9 (API 28) or later for the native experimental editor/runtime components. FireMotion requires an HTTPS FireMind API endpoint and network access; rendering occurs on the backend, not on the phone. No motion-model weights are downloaded to the phone.


## Shared model safety update

The shared backend/safety_pipeline.py is used by Fire 1 and FireMotion. All user chat input, client-supplied chat history and Fire 1 text output are checked by the 45 deterministic FM01–FM45 rules plus supplemental age-appropriate restrictions.

FireMotion plain-text screenplays pass through the shared checks before planning. Its output path is deliberately constrained to built-in scene assets and fixed procedural actions; it does not accept imported images, videos, arbitrary models or executable scripts. Validated dialogue lines may appear as bounded subtitle captions. After rendering, ffprobe verifies codec, dimensions, frame rate, duration and file bounds. This restricted generator path is not a general visual moderation model and does not make arbitrary third-party visual files safe.

Standalone image and hosted video generation remain disabled. The production inference gate remains closed pending deployment, privacy and security review. See SHARED_SAFETY_PIPELINE.md.




## Server-side FireMotion motion model

FireMotion can use SprongMotion-14M, a compact Apache-2.0 text-to-motion model. On first use, the backend fetches its 33.3 MB GGUF file to `/data/firemotion/models`, verifies SHA-256, and generates a BVH motion timeline on server CPU. Blender retargets the 22-joint movement to the FireMotion rig. No GPU, paid inference API, Android model download or phone-side inference is involved. If the optional native runtime or model is unavailable, the renderer uses its procedural movement fallback.

The model is not a video generator: it has no fingers or precise object contact, accepts English motion prompts, and may produce takes requiring cleanup. Blender still builds the set, props, materials, cameras and final MP4. A Project ZIP includes the animated `.blend` project and a static OBJ/MTL character mesh for Blockbench editing.


## Cloud-only / no-device-compute mode (current direction)

The product requirement is that user phones and personal computers must not run AI inference, download model weights, perform Blender rendering, generate video or act as P2P workers. Devices are thin clients only. Normal UI, network and playback still require a small amount of device CPU/RAM; the app does not use model-sized memory or local AI compute.

The first managed remote inference prototype is in [cloudflare/](cloudflare/README.md):
- Chat is routed to Cloudflare Workers AI using Gemma 4.
- The phone sends text to a Cloudflare Worker and receives the answer; model execution happens on Cloudflare infrastructure.
- Cloudflare Workers AI currently includes a finite 10,000-Neuron daily allocation on the Free plan, shared by the Cloudflare account. This is not unlimited capacity.
- A Cloudflare access secret is required for private testing and must be stored as a Worker secret, never in the APK or GitHub.
- General image generation and video/FireMotion generation are disabled in this prototype. Do not claim they work until a safe, supported cloud model and review path are implemented.

GitHub is only the source/release/model-metadata store. It is not the inference runtime or private job database. P2P compute is rejected because it would require user devices to perform work; P2P may only be used for optional, user-approved file transfer. If the managed cloud provider is unavailable or its free quota is exhausted, the app must report that service is unavailable rather than compute on user devices.

See [P2P_ARCHITECTURE.md](P2P_ARCHITECTURE.md) for the binding no-device-compute policy and [cloudflare/README.md](cloudflare/README.md) for deployment and limitations.
