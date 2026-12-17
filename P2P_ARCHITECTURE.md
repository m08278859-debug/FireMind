# FireMind P2P — FireMotion compute mesh v1

> **STATUS: P2P worker queue and a voluntary Kimodo worker agent are implemented in code. The mesh is disabled by default and has not been live-tested with a remote worker yet.**

## What v1 does

FireMotion uses a peer-compute pool. The Android app creates an animation job; a trusted volunteer worker pulls it and runs the model on its own computer. Model weights stay on the worker computer, not on the requesting phone.

The first supported capability is:

- Model: official NVIDIA Kimodo-SOMA-RP-v1.2.
- Task: text-to-human motion.
- Output: BVH skeleton animation.
- Worker runtime: the official `kimodo_gen` command.
- Worker agent: `worker/firemind_peer.py`.

The official Kimodo implementation provides a CLI; its output can include BVH using `--bvh` and `--bvh_standard_tpose`. The current model documentation recommends a GPU with about 17 GB VRAM for full GPU generation. It notes that `TEXT_ENCODER_DEVICE=cpu` reduces text-encoder VRAM use; it does not make the entire model lightweight. See the [official Kimodo repository](https://github.com/nv-tlabs/kimodo) and [CLI guide](https://research.nvidia.com/labs/sil/projects/kimodo/docs/user_guide/cli.html).

## Architecture: brokered peer compute

The v1 network has a coordinator because peers are often behind NAT and cannot reliably accept inbound connections.

1. An Android client submits a text prompt and receives a job ID.
2. The gateway checks the installation quota and the availability of a compatible volunteer peer.
3. A peer agent connects outbound over HTTPS and polls for tasks.
4. The coordinator leases one task to one compatible peer.
5. The peer runs the official Kimodo CLI locally and generates a BVH file.
6. The peer uploads the BVH to the coordinator.
7. The coordinator checks the BVH signature, size, job ownership and worker lease, then makes the result available only to the requesting installation.
8. The Android client verifies the SHA-256 hash and offers the BVH file for saving.

The coordinator stores prompt payloads and result files (Base64) temporarily in its SQLite P2P database. Completed and failed jobs are eligible for cleanup after 24 hours; unfinished jobs expire after 30 minutes. A worker lease lasts 120 seconds and is renewed by heartbeats while generation is running. Terminal jobs are reconciled against per-installation quota reservations when the client or another authenticated endpoint reconnects.

## What is and is not P2P

**P2P compute is used:** the inference itself runs on another participant's own device, not on a paid FireMind generation API.

**This is not yet a fully decentralized transport:** the coordinator currently relays prompt payloads and result files. Direct worker-to-worker/WebRTC data channels, libp2p DHT discovery, relay fallback, NAT hole punching, and Android phone-as-worker mode are not implemented. The API reports this explicitly as `brokered_peer_compute_v1`.

## Opt-in and security

- `FIREMIND_P2P_ENABLED=0` is the default.
- Server-only `FIREMIND_P2P_ENROLLMENT_TOKEN` gates worker enrollment; it is a shared registration secret, not a one-time code.
- Server-only `FIREMIND_P2P_ADMIN_TOKEN` separately protects worker-list and revocation endpoints. Volunteers must never receive it.
- Server-only `FIREMIND_P2P_TOKEN_PEPPER` hashes unique worker tokens.
- Each worker receives a random token once; the worker agent saves it locally with restrictive file permissions where supported.
- Worker capabilities are allowlisted. v1 only accepts `kimodo-soma-rp-v1.2-bvh`.
- The worker checks that the locally installed `kimodo_gen` CLI starts before registration, executes a fixed argument list with `shell=False`, and passes an allowlisted environment to the model process; no remote shell commands, arbitrary scripts, or API tokens are forwarded.
- Tasks and results have size limits, leases, ownership checks, file-format checks and per-installation quotas.
- The worker is started manually by the device owner. This script does not install a background service, autorun, or use devices without consent.
- The production inference gate remains closed until the responsible adult project operator completes security, privacy, provider/peer location, and deployment review.

## Privacy boundary

A worker must process a prompt in memory to generate motion. The worker operator can technically see the prompt during inference. The coordinator also receives the prompt and result file. HTTPS protects network transport, but it does not hide content from the coordinator or the worker operator. There is no end-to-end encryption from the requesting phone directly to the worker in v1.

Only connect nodes whose operators and processing locations are trusted and disclosed. Do not send personal, identifying, confidential, or private prompts to unknown peers. The coordinator stores job payloads and result bytes in the P2P SQLite volume; FireMind does not add application-level encryption at rest, so the server operator must protect the volume and backups. Adding arbitrary volunteer nodes before trust, data-protection, retention, and location review would be unsafe.

The gateway checks the BVH structure, file size, job/worker ownership, and computes a SHA-256 hash for transfer integrity. This does **not** prove that an untrusted worker actually ran Kimodo or that the motion is high quality. Use only trusted peers and review the resulting animation before relying on it.

## Supported tools

- **Blender:** can import BVH when its BVH importer is enabled. The BVH animation must be retargeted to the intended character rig; no automatic arbitrary-rig retargeting is included.
- **Blockbench:** remains bundled as a 3D model editor. Native BVH animation import is not implemented.
- **Source Filmmaker:** direct SMD/DMX export and project integration are not implemented.
- **Video generation, Uthana, 2D frame animation and full-scene synthesis:** not provided by this P2P worker v1.

## Setup

See [worker/README.md](worker/README.md) for installing the official Kimodo environment on a volunteer worker and starting the agent. The model weights are fetched to that worker machine by the official Kimodo installation/runtime; they are not downloaded to the Android app.

For server-side configuration, copy the P2P variables from `.env.example` into the server's private `.env`. Use distinct random secrets and never commit them. Keep `FIREMIND_P2P_ENABLED=0` until the server, worker owner, data flow, and safeguards have been reviewed.

## Remaining work

- Live integration test with at least one trusted NVIDIA-GPU worker.
- Direct libp2p/WebRTC data plane and peer discovery.
- Worker revocation/admin UI and operational monitoring.
- Mobile worker mode (opt-in only; battery, thermal, charging and data-use controls).
- Blender armature retargeting automation and optional FBX/SMD/DMX exporters.
- Additional local model adapters for 2D animation and video. No provider is silently used when there is no peer.
