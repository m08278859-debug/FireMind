# FireMind

FireMind is an Android chat client for the Fire 1 GGUF model, plus a small HTTP gateway for a separately hosted `llama.cpp` inference server.

## Current state

- Android client source and GitHub Actions APK build workflow are included.
- A Docker Compose setup is included for a model server and an API gateway.
- The model file is fetched from the Hugging Face repository configured in `docker-compose.yml`.
- The APK does not contain model weights. This avoids a large model download to each phone, but the chat needs internet access to the inference server.
- This is an initial integration scaffold, not a newly trained foundation model. Fire 1 currently points at the Qwen2.5-Coder-0.5B GGUF file supplied in the Hugging Face repository.
- **No cloud inference server is currently deployed.** The app cannot generate real model answers until an eligible host is provisioned, the GGUF is downloaded, and the server passes its health check.

## Android APK

Open the `android/` directory in Android Studio, or download the `FireMind-debug-apk` artifact from GitHub Actions.

In the app, open Settings and enter the deployed HTTPS endpoint and the generated API key. The key stays in app memory for the current process; it is not embedded in the APK or persisted to shared preferences.

## Recommended free deployment

The current tested target is Oracle Cloud Always Free Ampere A1, up to 2 OCPUs and 12 GB RAM. This is limited capacity, not unlimited hosting or guaranteed uptime. Idle instances can be reclaimed. Account registration includes identity verification and payment-card details; an adult account holder must review the terms and verify that the VM is Always Free.

See `infra/oracle/README.md` for the one-time setup and `infra/oracle/cloud-init.yaml` for the bootstrap script.

## Local/self-hosted test

Requirements: Docker Engine and Docker Compose, plus a machine with enough RAM for the GGUF model and inference context.

1. Copy `.env.example` to `.env`.
2. Set a long random `FIREMIND_API_KEY` in `.env`.
3. Ensure `MODEL_URL` points to the exact public GGUF file, or set `HF_TOKEN` in the private server-side `.env` if access is restricted.
4. Run `docker compose up --build`.

The gateway binds to `127.0.0.1:8000` so it is not directly exposed publicly. Put it behind a trusted HTTPS reverse proxy.

## Important limitations

- Qwen2.5-Coder 0.5B is a small coding-focused model, not a ChatGPT-scale general model. Its answer quality and reasoning are limited.
- The 45-filter / 6-model FireMind Security Core discussed in the project plan is **not implemented** in this scaffold.
- Hugging Face model storage alone does not run inference.
- The first prototype does not implement accounts, cloud chat history, file uploads, image/video generation, or admin analytics.

## Project layout

- `android/`: Android app source.
- `backend/`: FastAPI gateway.
- `docker-compose.yml`: model download, llama.cpp and gateway.
- `infra/oracle/`: Oracle Always Free bootstrap, HTTPS and setup docs.
- `.github/workflows/android.yml`: debug APK build.
