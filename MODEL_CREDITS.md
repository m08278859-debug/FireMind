# FireMind — runtime and asset credits

## Fire 1 model

- Model file: qwen2.5-coder-0.5b-instruct-q4_k_m.gguf.
- Source: the project's public Fire100/Fire_1 Hugging Face repository.
- Runtime: llama.cpp, self-hosted as a Docker service.
- Model downloads are performed over HTTPS from the public model repository. Inference requests are sent only to the FireMind operator's own llama.cpp service. No hosted inference API token is required.
- The model is a small coding-focused model, not a newly trained general-purpose or ChatGPT-scale model. Verify the exact file hash and upstream license before redistribution.

## FireMotion renderer

- Blender is installed into the backend image for background 3D scene creation and Eevee rendering. Blender is GPL-3.0-or-later; its own license and notices must be retained for redistribution.
- ffmpeg/ffprobe are installed from the base Linux distribution packages for MP4 encoding and media validation. Retain the license notices associated with the exact distribution build.
- The FireMotion scene is generated from built-in primitives, materials, a rig and fixed motion presets. It does not download or call Kimodo, Uthana, Wan, Replicate, Hugging Face Inference Providers or any other paid generation API.

## Removed hosted models

The former server adapters for sprited/kimodo on Replicate, uthana/text-to-motion-diffusion-v2 on Replicate and Wan 2.2 through Hugging Face Inference Providers have been retired from FireMotion. Their provider tokens and paid toggles were removed from the runtime configuration. No requests are sent to those providers by the current FireMotion code.

## Legacy Android experiments

The repository retains earlier optional local image/motion prototypes and their third-party runtime notices. They are separate from the current FireMotion studio and are not used by the self-hosted Blender renderer. Review the corresponding upstream licenses before enabling or redistributing those experiments.
