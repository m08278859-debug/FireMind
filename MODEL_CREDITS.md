# FireMind — runtime and asset credits

## Fire 1 model

- Model file: qwen2.5-coder-0.5b-instruct-q4_k_m.gguf.
- Source: the project's public Fire100/Fire_1 Hugging Face repository.
- Runtime: llama.cpp, self-hosted as a Docker service.
- Model downloads are performed over HTTPS from the public model repository. Inference requests are sent only to the FireMind operator's own llama.cpp service. No hosted inference API token is required.
- The model is a small coding-focused model, not a newly trained general-purpose or ChatGPT-scale model. Verify the exact file hash, provenance and license before redistribution.

## FireMotion renderer

- Blender is installed into the backend image for background 3D scene creation and Eevee rendering. Blender is GPL-3.0-or-later; its own license and notices must be retained for redistribution.
- ffmpeg/ffprobe are installed from the base Linux distribution packages for MP4 encoding and media validation. Retain the license notices associated with the exact distribution build.
- The FireMotion scene is generated from built-in primitives, materials, a rig and fixed motion presets. It does not download or call Kimodo, Uthana, Wan, Replicate, Hugging Face Inference Providers or any other paid generation API.

## Android app

- The app includes the Blockbench 5.2.4 web editor as an unmodified GPL-3.0-or-later component. The APK build workflow fetches the upstream tagged source and retains its license and build notice.
- The Android APK no longer builds or includes Stable Diffusion, SprongMotion or other local AI inference runtimes. The phone downloads no model weights; it submits jobs and streams the completed media file from the self-hosted backend. Fire 1's separate GGUF also remains server-side in its Docker volume.

## Removed hosted models

The former server adapters for sprited/kimodo on Replicate, uthana/text-to-motion-diffusion-v2 on Replicate and Wan 2.2 through Hugging Face Inference Providers have been retired from FireMotion. Their provider tokens and paid toggles were removed from the runtime configuration. No requests are sent to those providers by the current FireMotion code.
