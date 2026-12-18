# FireMind — no-device-compute policy

> **Binding product decision:** phones, tablets and users' personal computers must not perform AI inference, model execution, video generation, Blender rendering, P2P worker jobs or relay work. The P2P compute design is rejected.

## What runs where

- **Android:** thin client only. It displays the interface, sends a text request and receives the answer. It does not download GGUF/ONNX weights, run llama.cpp, Blender, video models or worker processes. Normal app UI and playback still use a small amount of device CPU/RAM; zero device resources is not technically possible.
- **Cloudflare Workers AI:** managed remote inference for the first cloud chat prototype. The owner does not rent or administer a VM, but Cloudflare still operates the remote compute servers.
- **GitHub:** source code, app releases, model metadata, checksums, licenses and public release assets where redistribution is allowed. GitHub is not a model runtime, private chat store, queue or inference server.
- **P2P:** optional user-approved file transfer only. It must never recruit devices for compute or use a phone as a relay.

## Current cloud prototype

The `cloudflare/` folder contains a Cloudflare Worker gateway and test suite.

- Chat model: `@cf/google/gemma-4-26b-a4b-it`.
- Free Workers AI allocation: 10,000 Neurons/day for the whole Cloudflare account on Workers Free. It is finite and shared; it is not an unlimited per-user quota.
- Image and video generation are disabled in this prototype. The unrestricted image path remains closed until visual safety review is implemented, and the free Worker model setup does not provide the previous Blender/SprongMotion FireMotion renderer.
- The Worker requires `FIREMIND_ACCESS_TOKEN` as a Cloudflare secret. The Android app's API-key field sends that access token; the app holds it only in memory. This is a private-test arrangement, not a production multi-user authentication system.
- The Worker does not log prompts or responses and has a conservative text prefilter. The JavaScript regex port is not certified as exact parity with the Python safety pipeline; tests are required before enabling public use.

Deployment steps and current limitations are in [cloudflare/README.md](cloudflare/README.md).

## Why P2P cannot be the compute solution

P2P computation means another participant's device runs the model or renderer. That directly violates the no-device-compute requirement, so FireMind must not use it for AI or media generation.

If FireMind refuses both a FireMind-managed server and all end-user compute, remote work must be supplied by an external managed cloud inference provider. A static GitHub repository cannot execute a neural network.

## GitHub storage boundary

Store only public project materials in GitHub:
- source and tagged releases;
- versioned manifests, checksums and license notices;
- model/runtime files only when their licenses allow redistribution and the release-size constraints are met.

Never upload private prompts, chat histories, access tokens, or generated personal videos into Git commits, Issues, Actions logs or public Release assets. GitHub Free has per-file, LFS, artifact and bandwidth quotas; storage is not unlimited.

## Security and privacy requirements

1. Do not embed Cloudflare API tokens or shared provider credentials in the APK or repository.
2. Keep the Worker access token out of GitHub. Create it as a Cloudflare secret and use only for trusted private testing.
3. Do not publish a shared-token Worker endpoint to many users. The current token is a temporary private-test gate, not per-user identity or a complete anti-abuse system.
4. Prompts are transmitted to Cloudflare for inference. Review provider terms and privacy controls before sending personal data; do not send passwords, account details or other secrets.
5. Keep the account on the Free plan if the goal is no charges. Do not enable paid billing or prepaid credits to bypass the daily limit.
6. If the cloud provider is unavailable or the free allowance is exhausted, show an unavailable/limit message. Never fall back to local AI or peer computation.
7. Keep FireMotion generation disabled until an appropriate remote video/3D provider and visual safety review are available.

## Official documentation

- Cloudflare Workers AI pricing: https://developers.cloudflare.com/workers-ai/platform/pricing/
- Cloudflare Workers AI model list: https://developers.cloudflare.com/workers-ai/models/
- Cloudflare Workers AI bindings: https://developers.cloudflare.com/workers-ai/configuration/bindings/
- GitHub large files and releases: https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github
- GitHub Additional Product Terms: https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features
