# FireMind — device microtask policy

> **Product decision:** weak phones must never execute AI models or media generation. The only acceptable device-side work is tiny, bounded client/utility work. No device is recruited as an AI worker.

## What a phone may do

Normal foreground client work only:
- trim and validate the user's text input (length/format checks);
- encode/decode a small JSON request;
- send the request over HTTPS and display the returned text;
- optionally verify a small public manifest/checksum when the user explicitly requests it.

This work is not distributed neural-network computation. It does not make a model run without a remote inference provider.

## What a phone must never do

- download, cache, load or execute GGUF/ONNX/other AI model weights;
- run llama.cpp, inference, training, embeddings or model layers;
- generate images, audio or video;
- run Blender, render scenes, transcode media or process large files;
- run peer-provided scripts, arbitrary code, containers or plugins;
- become a P2P compute worker, relay, background daemon or always-on service;
- process another person's prompts or private files as a compute job.

Android continues to use ordinary UI/network CPU and RAM. Claiming zero device use would be false.

## Guardrails for any future optional microtask feature

No peer-task runner is implemented in the current Android app. If deterministic utility microtasks are added later, they must pass every rule below before a task is accepted:

1. The user explicitly opts in, and the app is in the foreground.
2. One task at a time; allow only built-in data-only operations (text normalization, JSON validation, small public-manifest checksums). Never execute code received from another device.
3. Maximum input 256 KiB and maximum output 256 KiB.
4. Maximum 250 ms wall-clock deadline per task, with cancellation on timeout; no retry loop.
5. At least 30 seconds between microtasks.
6. Start only while charging, battery at least 70%, battery saver off, device interactive, battery temperature below 38.0 °C where reported, and Android thermal status is NONE or LIGHT. If a required signal is unavailable or the device becomes warm, reject/cancel the task.
7. No background execution, wake locks, persistent worker service, large temporary files or network relay.
8. No personal prompts, chat history, credentials, photos, videos or private documents may be sent to a peer for these tasks.

Android does not provide a reliable hard per-app CPU percentage cap. Therefore FireMind must not promise a fixed percentage such as “5% CPU”; the enforceable controls are tiny bounded inputs, one foreground task, a strict deadline, cooldown and thermal/battery checks.

## Where the heavy work runs

- **Android:** thin client. It prepares the small request, sends it, and displays the result.
- **Remote inference provider:** runs the actual neural network. The current proposed prototype is Cloudflare Workers AI, but it is not deployed until an operator configures it.
- **GitHub:** stores source, release metadata, checksums and permitted public assets. It is not an inference server, job queue or private chat store.
- **P2P:** not used for inference or device compute. A future direct file-transfer feature would be separate and user-approved.

If no remote inference provider is configured, FireMind must show that AI is unavailable. It must not secretly fall back to local models or peer compute.

## Current implementation status

- The Android chat client currently sends chat requests over HTTPS and does not include an AI model runtime.
- Cloudflare Worker code exists in `cloudflare/`, but requires an operator-owned Cloudflare account and secret and has not been deployed.
- The Worker currently supports text chat only; image, video and FireMotion generation are disabled in this cloud-only prototype.
- The Android app does not currently implement a P2P microtask scheduler. The limits above are mandatory acceptance criteria for any future implementation, not a claim that the scheduler already exists.
- The prior `backend/p2p_mesh.py` is a brokered prototype, not direct peer-to-peer networking, and it is not wired into the Android client.

## Accountless operation limitation

A static GitHub repository cannot execute an AI model. If the project must have no operator account, no external cloud provider, and no device inference, there is nowhere for the neural network to run. Tiny client-side utility tasks cannot replace neural-network inference. FireMind must state this limitation rather than pretend it has unlimited anonymous compute.

## GitHub storage and privacy boundaries

Store only public project materials in GitHub:
- source and tagged releases;
- versioned manifests, checksums and license notices;
- model/runtime files only when their licenses allow redistribution and release-size constraints are met.

Never upload private prompts, chat histories, access tokens, or generated personal media into Git commits, Issues, Actions logs or public Release assets.

## Security requirements

1. Never embed Cloudflare/provider API tokens or shared credentials in the APK or repository.
2. Never expose a shared Worker access token as a public multi-user authentication system.
3. Prompts are sent to the configured cloud provider for inference. Do not send secrets or sensitive personal information.
4. If the provider is unavailable or its free allowance is exhausted, show an unavailable/limit message. Never fall back to local AI or peer computation.
5. A responsible adult project operator must review account, privacy and billing settings before deployment. Keep paid billing disabled when targeting a free prototype.

## Official documentation

- Cloudflare Workers AI pricing: https://developers.cloudflare.com/workers-ai/platform/pricing/
- Cloudflare Workers AI model list: https://developers.cloudflare.com/workers-ai/models/
- Cloudflare Workers AI bindings: https://developers.cloudflare.com/workers-ai/configuration/bindings/
- GitHub large files and releases: https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github
- GitHub Additional Product Terms: https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features
