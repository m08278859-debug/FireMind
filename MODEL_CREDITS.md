# FireMind Animation — model and runtime credits

## Image model

- DreamShaper 8 LCM GGUF Q4_0
- Source: https://huggingface.co/haven-ai-companion/dreamshaper8-lcm-gguf
- Downloaded file: DreamShaper8_LCM_q4_0.gguf, 1.63 GB.
- Model license: CreativeML OpenRAIL-M. The license attached to the model applies; read the current card and license before using or sharing model outputs.
- Weights are not included in the repository or APK. FireMind downloads them only after the user chooses the Wi-Fi download option.

## Decoder

- TAESD decoder from https://huggingface.co/madebyollin/taesd
- File: taesd_decoder.safetensors, 4.9 MB.
- License: MIT. SHA-256: f0fb51dd10d41c26612c070fa0b52ea0215a5ff90792134b4971109dd713c019.

## Native inference runtime

- stable-diffusion.cpp: https://github.com/leejet/stable-diffusion.cpp
- Pinned source commit: 4e8a6eb8692b53011a12dada3ddef8a5c2cbcef3
- License: MIT (included in the APK build assets).
- Built CPU-only for Android arm64. No cloud API, P2P, Snapdragon NPU or provider key is needed for local image inference.

## Scope

This feature creates still images only. It is not a video model, motion model, 3D mesh generator or automatic rigging system. Prompt and generated image data stay in the local inference pipeline after model download.


## Motion model

- Model: SprongMotion-14M v1.0 Q8_0
- Source: https://huggingface.co/SegerEnd/SprongMotion-14M
- File: SprongMotion-14M-v1.0-Q8_0.gguf, 33,337,824 bytes.
- SHA-256: 68fbd311a0d7d75f60508b35254171583c85880e7e124140457b57ac84c5de9d.
- License: Apache-2.0; see the model card for additional use restrictions and attribution.
- FireMind downloads the model only when the user requests it. It is not bundled into the APK.
- Capability: English text prompt to 22-joint human skeleton motion at 20 FPS, with clips up to 10 seconds, loops and BVH export. It is not a video generator, character generator, face animation model, or a full animation studio.

## Motion runtime

- Project: https://github.com/SegerEnd/sprongmotion-runtime
- Pinned source commit: e11fe9ae04cefdf964345670eea0427e4d0049a3
- License: Apache-2.0; source LICENSE and NOTICE are copied into APK third-party notices.
- The runtime is built into FireMind's ARM64 JNI library; it runs locally on the phone.


## FireMotion P2P motion model

- Official implementation: https://github.com/nv-tlabs/kimodo
- Worker command: `kimodo_gen` from the official NVIDIA Kimodo package.
- Model selected by the worker: `Kimodo-SOMA-RP-v1.2`.
- Model family: NVIDIA Kimodo, a kinematic motion diffusion model for human/robot motion.
- Output used by FireMind P2P v1: BVH (`--bvh --bvh_standard_tpose`).
- The Kimodo source repository is Apache-2.0. The model checkpoint uses the NVIDIA Open Model license referenced by the official model table; read the model card and the license for the exact checkpoint before use or redistribution.
- No Kimodo weights are bundled into the Android APK or downloaded to the requesting phone. The official Kimodo runtime downloads/loads weights on the volunteer worker machine.
- Workers should follow NVIDIA's current installation, memory, model-license, and usage requirements.
- The P2P app submits a text prompt and receives BVH. It does not claim to generate a complete character, a facial performance, a full scene, or an SFM project.
- FireMind does not redistribute Kimodo weights.

See `P2P_ARCHITECTURE.md` and `worker/README.md` for current P2P data flow and setup.
