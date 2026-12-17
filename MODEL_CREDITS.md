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

## SprongMotion text-to-motion model and runtime

- Model: `SprongMotion-14M-v1.0-Q8_0.gguf` by Seger Endendijk, repository: https://huggingface.co/SegerEnd/SprongMotion-14M.
- Model revision: `f1c84bf`; expected size: 33,337,824 bytes; expected SHA-256: `68fbd311a0d7d75f60508b35254171583c85880e7e124140457b57ac84c5de9d`.
- Model license: Apache-2.0. The Docker image preserves the upstream LICENSE and NOTICE from the same model revision. Credit to Seger Endendijk (segerend.nl) is included.
- Runtime source: https://github.com/SegerEnd/sprongmotion-runtime, Apache-2.0, version 1.1.0, pinned commit `e11fe9ae04cefdf964345670eea0427e4d0049a3`. CI and Docker compile the native CPU runtime from that fixed commit and retain its LICENSE and NOTICE.
- The separate upstream Blender add-on is GPL-3.0-or-later and is **not** bundled. FireMind calls the Apache-2.0 C runtime directly, exports BVH, and uses Blender's built-in BVH importer.
- Model weights are downloaded on first use to the server's persistent `/data/firemotion/models` directory; they are not packaged in, cached by, or downloaded to the Android APK.
- Limitations: English text input, 22 joints at 20 FPS, no finger joints or precise object contact, and outputs may need retiming/cleanup.
