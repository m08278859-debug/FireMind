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


## Cloud FireMotion model

- Model deployment: `sprited/kimodo` on Replicate, pinned to version `17111248e89aa145d768cc1e5f7baae228f69d854b996b860becfee287379545`.
- Model family: NVIDIA Kimodo.
- Deployment status: unofficial community deployment; it is not operated by NVIDIA.
- Output formats exposed by FireMind: GLB and BVH.
- No Kimodo weights are bundled into or downloaded by the Android app. Generation runs on the hosted provider using the server-only `REPLICATE_API_TOKEN`.
- Follow the upstream Kimodo/NVIDIA Open Model License, Meta Llama 3 and LLM2Vec terms, and the hosting provider's terms. This repository does not redistribute those weights.
- The model generates skeletal motion data. It does not supply a finished character mesh, production rig retargeting, facial performance, or a finished scene.
- Provider requests may consume paid credits. The adult project operator must manage provider access and secrets; no provider token is included in this repository.

 
## Optional cloud motion model

- Model: `uthana/text-to-motion-diffusion-v2`, official Uthana model hosted on Replicate.
- Output formats: GLB and FBX; rigged biped motion.
- No model weights are bundled into or downloaded by Android. The model runs remotely through the server-only Replicate token.
- It is disabled by default via `FIREMOTION_UTHANA_ENABLED=0`; explicit server-operator enablement is required.
- The model does not generate facial animation or scene physics. See its current model card for license, terms, and provider pricing before enabling; no weights are redistributed by FireMind.
