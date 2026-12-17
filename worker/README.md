# FireMind volunteer P2P worker

This is an opt-in compute node. It runs the official NVIDIA Kimodo model on the worker machine and sends the generated BVH back to FireMind. The Android creator app does **not** download model weights.

## What this node does

- Joins FireMind using a server enrollment token (shared with the server operator).
- Receives a single fixed task type: Kimodo-SOMA-RP-v1.2 text-to-motion, exported as BVH.
- Executes the local `kimodo_gen` CLI with a fixed argument list and `shell=False`; it never runs commands supplied by other peers.
- Renews its job lease while inference is running.
- Uploads only the generated BVH file to the coordinator.
- Stores its individual worker token in `~/.firemind/worker.json` with restrictive file permissions where supported.

## Requirements

- A computer that can run NVIDIA's official Kimodo environment. NVIDIA's current documentation says full local GPU generation uses about 17 GB VRAM; setting `TEXT_ENCODER_DEVICE=cpu` reduces text-encoder VRAM use, but it does not make the entire model lightweight. FireMind v1 uses 150 diffusion steps for a higher-quality starting clip, which increases processing time. See the [official Kimodo documentation](https://github.com/nv-tlabs/kimodo).
- The Kimodo environment and the `kimodo_gen` command installed locally.
- Python 3.10+ and the package in `requirements.txt`.
- A trusted HTTPS FireMind API endpoint and a private enrollment token supplied by the server operator.

The official Kimodo command automatically obtains its model files on the **worker machine** the first time generation is requested. That download does not happen on the Android phone. A volunteer worker should check the model's license, data policy, disk use, and GPU requirements before joining.

## Start

1. Install the official NVIDIA Kimodo environment on the computer and verify that `kimodo_gen --help` works locally.
2. Install this worker's small HTTP dependency:

   `python -m pip install -r worker/requirements.txt`

3. Set the server details in the worker's environment:

   - `FIREMIND_API_URL`: HTTPS URL of the FireMind API.
   - `FIREMIND_P2P_ENROLLMENT_TOKEN`: private server enrollment/admin secret supplied by the responsible server operator.
   - Optional `FIREMIND_KIMODO_CLI`: path to the `kimodo_gen` executable.
   - Optional `FIREMIND_P2P_WORKER_NAME`: display name for this node.

4. Start:

   `python worker/firemind_peer.py`

The worker enrollment secret is a shared server-side registration secret, not a one-time code. The worker receives a separate unique worker token and saves it locally. Keep all secrets private. To replace a node's identity, run `python worker/firemind_peer.py --re-enroll`; then revoke the old node in the server's P2P administration API. The same enrollment token also authorizes the P2P admin routes, so it must be handled only by the responsible server operator.

## Server-side worker administration

The responsible server operator uses a separate private `FIREMIND_P2P_ADMIN_TOKEN` to inspect and revoke nodes. The worker enrollment secret must not grant administrative rights. Keep both secrets only on the server; give a trusted worker operator only the enrollment secret needed to register that worker.

- List registered nodes: `GET /v1/p2p/admin/workers`
- Revoke a node: `POST /v1/p2p/admin/workers/{worker_id}/revoke`

Both endpoints require the separate `FIREMIND_P2P_ADMIN_TOKEN` as a Bearer token. The `FIREMIND_P2P_ENROLLMENT_TOKEN` is not accepted by administrative endpoints. Revoking a worker invalidates its worker token and returns its active job to the queue (or fails it after repeated attempts). A replaced worker should enroll again and receive a new identity.

## Privacy and consent

A peer performs inference on the prompt it receives. The peer operator can technically see that prompt while it is being processed. Do not join unknown nodes with private or identifying prompts. Only connect to nodes whose operator and processing location are trusted and disclosed. The v1 coordinator relays prompts and result files; it does not provide end-to-end encryption from the requesting phone through to the worker. HTTPS protects each network connection but does not hide prompts from the coordinator or worker operators.

Workers are voluntary: they should be started by the device owner, remain visible while running, and be stopped with Ctrl+C. This script does not install itself as a service, start at boot, or run in the background without consent.

## What is not included yet

- Direct peer-to-peer data channels, libp2p DHT, WebRTC/NAT hole-punching, and relay fallback are not implemented. v1 is a brokered P2P compute pool: workers pull tasks and return results through the FireMind coordinator.
- Mobile Android worker inference is not implemented. Android is currently the requesting client; desktop GPU machines are the first supported compute nodes.
- Uthana and Wan are not part of this P2P worker. The v1 node supports Kimodo BVH only.
- Automated retargeting onto an arbitrary character, facial animation, props/physics, Blender rendering, and Source Filmmaker export are not implemented.
