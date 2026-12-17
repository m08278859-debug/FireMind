# FireMind

FireMind is an Android chat client for the Fire 1 GGUF model, plus a small HTTP gateway for a separately hosted `llama.cpp` inference server.

## Current state

- Android client source and GitHub Actions APK build workflow are included.
- A Docker Compose setup is included for a model server and an API gateway.
- The model file is fetched from the Hugging Face repository configured in `docker-compose.yml`.
- **No inference server is currently deployed or running.** The app cannot generate model answers until a server with sufficient RAM/CPU (or GPU) is deployed and its HTTPS address is entered in app Settings.
- The APK does not contain model weights. This avoids a large download inside the app, but means the chat requires an internet connection to the deployed server.
- This is an initial integration scaffold, not a trained FireMind foundation model. Fire 1 currently points at the Qwen2.5-Coder-0.5B GGUF file supplied in the Hugging Face repository.

## Android APK

Open the `android/` directory in Android Studio, or let GitHub Actions build a debug APK after pushing changes. The workflow artifact is named `FireMind-debug-apk`.

In the app, open Settings and enter the deployed API base URL, for example `https://your-server.example`. Enter an API key only if the gateway has `FIREMIND_API_KEY` configured. The key stays in app memory for the current process; it is not embedded in the APK.

## Start the inference stack (self-hosted test)

Requirements: Docker Engine and Docker Compose, plus a machine with enough memory for the GGUF model and inference context.

1. Copy `.env.example` to `.env`.
2. Set a long random `FIREMIND_API_KEY` in `.env` before exposing the gateway to a network.
3. Review `MODEL_URL` in `docker-compose.yml`; it must point to the exact GGUF file in your Hugging Face repository.
4. Run `docker compose up --build`.
5. The gateway listens on port 8000. Put it behind HTTPS before using it over the public internet.

The stack uses a separate `llama.cpp` container for model inference and a FastAPI gateway for authentication and health checks. The model weights are downloaded to a Docker volume, not to the Android device.

## Configuration

- `MODEL_URL`: direct Hugging Face resolve URL for the GGUF file.
- `MODEL_PATH`: model file path inside the shared Docker volume.
- `FIREMIND_API_KEY`: optional locally, but set it to a strong secret before public exposure.
- `LLAMA_SERVER_URL`: internal URL of the llama.cpp container.
- `FIREMIND_ALLOWED_ORIGINS`: CORS allowlist for browser clients.

## Important limitations

- The Qwen2.5-Coder 0.5B model is a small coding-focused model, not a ChatGPT-scale general model. Its answer quality and reasoning are limited.
- The 45-filter / 6-model FireMind Security Core discussed in the project plan is **not implemented in this scaffold**. Do not describe the app as having that safety system until it has actually been built and tested.
- This repository does not include a cloud hosting subscription or allocated compute. Hugging Face model storage alone does not run inference.
- The first prototype does not implement accounts, cloud chat history, file uploads, image/video generation, or admin analytics.

## Project layout

- `android/`: Android app source.
- `backend/`: FastAPI gateway.
- `docker-compose.yml`: local/self-hosted inference stack.
- `.github/workflows/android.yml`: debug APK build.
