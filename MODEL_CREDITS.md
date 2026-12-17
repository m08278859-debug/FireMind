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
