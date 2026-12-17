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
- Image/video/audio generation, accounts, persistent chat history, admin analytics: not implemented.
- Deep reasoning and image/video quota ceilings are registered (45 / 59 / 59 per installation), but those features are not connected and therefore are not yet consumed.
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
