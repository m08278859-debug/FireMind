# FireMind P2P — GitHub storage + distributed peer compute

> **STATUS: target architecture / not implemented.** The current Android app still expects the existing API backend. The old `backend/p2p_mesh.py` is a brokered prototype: tasks and results pass through a coordinator API and SQLite. It is not a serverless P2P network and must not be presented as one.

## Decision

FireMind should not require a FireMind-owned, always-on inference server for its eventual P2P mode.

- **GitHub is the public distribution and version source:** app source, signed release manifests, checksums, model/runtime metadata, licenses, and distributable static model packages.
- **Peers provide compute:** a device explicitly enrolled as a worker advertises its capabilities, receives an approved task directly from another peer, runs the task locally, and returns the result directly to the requester.
- **The requester keeps control:** a job is not sent to another peer unless the user explicitly chooses P2P and approves the task/data being shared.
- **Private chats, prompts, generated personal files, worker tokens, and per-user job queues do not belong in the GitHub repository or public Releases.** They remain on the device or are sent directly to the selected trusted peer.

GitHub is not the compute engine, a live queue, or a private user database.

## What GitHub stores

1. Source code and tagged app releases.
2. A small versioned manifest describing supported worker builds, model IDs, exact versions, licenses, SHA-256 hashes, and download locations.
3. Public model/runtime binaries only when redistribution is permitted by their licenses and source terms. Prefer immutable Release assets; do not commit large binary weights into normal Git history.
4. Signed update metadata so a worker can verify that the downloaded package is the expected release.

GitHub limits regular repository files to 100 MiB and recommends keeping repositories small. Git LFS on GitHub Free has plan quotas; it is not unlimited storage. GitHub Release assets are a better fit for immutable public packages, but each individual asset must be under 2 GiB. Never upload private user prompts, generated personal videos, or account secrets to a public repository or Release.

Official limits:
- https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github
- https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage
- https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases

## Peer network without a FireMind-owned backend

### Local network first

The first working version should discover paired devices on the same Wi-Fi/LAN and connect directly. Pairing is explicit (QR code / short verification code), and each device has its own cryptographic identity. The connection is mutually authenticated and encrypted.

LAN mode can work without a cloud coordinator. It does not provide global discovery across the internet.

### Internet P2P

For peers on different networks, use a maintained peer networking stack such as libp2p with authenticated encrypted transport, DHT discovery, NAT detection, and hole punching. Some network combinations still cannot establish a direct connection. A relay or another reachable peer may be needed as a fallback; the relay forwards encrypted traffic but is still an infrastructure dependency. With absolutely no bootstrap peers, signaling, relay, or manual exchange of connection details, arbitrary devices on the public internet cannot reliably discover and connect to each other.

Possible fallback order:
1. Direct connection to a known paired peer.
2. DHT discovery and direct hole-punch attempt.
3. A community/user-operated relay, only when both sides allow it.
4. Clear offline/unavailable status; never silently upload private job data elsewhere.

Network background:
- https://docs.libp2p.io/concepts/hole-punching/
- https://webrtc.org/getting-started/peer-connections

## Compute model

A peer advertises only capabilities it has actually installed and passed self-tests for.

- **Fire 1 text inference:** a worker with the matching local model/runtime can process a user-approved request.
- **SprongMotion:** a compatible worker with the exact model and runtime can generate a supported body-motion result.
- **Blender rendering:** initially requires a desktop/laptop worker with Blender, ffmpeg and ffprobe. A phone is not automatically a replacement for a desktop renderer.
- **Android client:** can create scenarios, find paired peers, approve jobs, monitor progress, and receive files. Optional Android worker capabilities must be separately implemented and benchmarked; they must not be advertised before they work.

A P2P network does not combine the RAM of several phones into one large RAM pool. In the first release, one compatible worker should execute one self-contained job. Splitting independent shots across several workers can be evaluated later, with deterministic assembly and validation.

## Privacy and trust rules

A remote worker necessarily receives the input needed to compute its task. Encryption protects data in transit, but it does not prevent the worker operator from inspecting plaintext while the model runs.

Therefore:
- Private chat history stays local and is never bundled into a generation task.
- P2P sharing is opt-in per task and shows the peer identity and requested data first.
- Only trusted/pinned peers may receive user-provided text or media. Public anonymous peers are restricted to public test jobs.
- Every peer has a revocable identity; every job has a unique ID, expiry, size limits, and a signed assignment.
- Verify worker package signatures, model hashes, result hashes, MIME/container, and output bounds.
- Never execute code, plugins, scripts, or model-supplied commands received from a peer.
- Workers run jobs in an isolated process with CPU, memory, disk, and time limits.
- Do not store prompts/results in GitHub Issues, Discussions, commits, Actions logs, or public artifacts.
- No common API key embedded in the APK. No peer can impersonate another by choosing its display name.

End-to-end encrypted transport does not make an untrusted worker confidential: the worker must see the task input in order to compute it. Users must be told this before sharing.

## Existing code that must not be mistaken for serverless P2P

`backend/p2p_mesh.py` currently implements a brokered queue. A central backend registers workers, stores job payloads/results in SQLite, and assigns leases. The task/result transport is not direct peer-to-peer, and it has no integrated Android discovery, no direct QUIC/WebRTC data channel, and no complete trust UX. It is not enabled by the current app. Do not deploy it as a serverless solution or send real private prompts through it.

The current FireMotion route still uses the self-hosted backend, persistent SQLite queue, and server-side Blender renderer. The production inference gate also remains closed. Both facts must remain visible until the replacement P2P implementation is tested end to end.

## Implementation stages

1. **P2P foundation (LAN):** peer identity, QR pairing, local discovery, authenticated encrypted direct connection, explicit trust/revocation, simple health/capability exchange.
2. **Direct file transfer:** bounded encrypted transfer, resumable chunks, hashes, no GitHub upload of personal files.
3. **Worker protocol:** signed task envelope, short lease, capability matching, opt-in accept/decline, timeout/retry, result validation, resource limits.
4. **Fire 1 worker:** one supported local model/runtime, no private conversation history in the task.
5. **FireMotion worker:** SprongMotion task support, then a desktop Blender render worker and verified MP4/ZIP return.
6. **Internet discovery:** DHT, NAT traversal and optional user/community relays, with a clear fallback when direct connection is impossible.
7. **Independent security review:** threat model, malicious-worker tests, dependency review, key revocation, privacy review and teen-safe user experience.

Until the relevant stage is implemented and tested, the Android app must describe it as unavailable. Do not open public inference or claim that P2P is complete.


## Strict Android client-only policy

The Android phone is **never a compute worker** in the default FireMind design.

- The app must not download GGUF/ONNX/other AI weights, Blender binaries, model caches, training data or scene asset packs to Android.
- The app must not start model inference, Blender rendering, background worker tasks or P2P relay services on the phone.
- The phone advertises no compute capabilities and is never offered a worker lease.
- The phone stores only the app itself, small settings, peer identity/trust metadata, and small job-status metadata.
- Model files are fetched by the selected desktop/laptop worker directly from a verified GitHub Release asset (or another explicitly approved public source), then stored on that worker's own disk.
- Scenario text is sent only to a peer explicitly selected and trusted by the user. It is not uploaded to GitHub.
- Completed media is transferred directly from the worker to the phone. The app should stream playback and avoid a second full in-memory copy; saving a file is user-initiated. If the user chooses not to save it, the app must remove its temporary transfer file when playback/session ends.
- Network encryption, protocol framing and playback still need small transient RAM buffers. No app can use literally zero RAM; the requirement is **no model-sized memory, no model storage, no AI/Blender workload and no background compute on the phone**.

### Who supplies compute?

The first worker target is a Windows/Linux/macOS desktop or laptop that the owner explicitly installs and starts. Other suitable desktop peers may join only after explicit approval and self-tests. Android devices are client-only by default and cannot be opted into compute by a remote peer.

If there is no compatible desktop peer online, the app reports "No worker available" and does not fall back to a hosted server, GitHub Actions runner, or phone-side inference.

### No always-on FireMind server: what still has to exist?

LAN discovery can work locally without a FireMind server. Internet-wide peer discovery is harder: devices behind NAT/firewalls often cannot accept direct inbound connections. Hole punching needs coordination/peer discovery, and some networks require a relay. This can be supplied by community-operated bootstrap/relay peers rather than a FireMind-owned server, but it is still network infrastructure and cannot be replaced by a static GitHub file in every case. See the libp2p NAT/hole-punching explanation: https://docs.libp2p.io/concepts/hole-punching/.

A strict no-relay mode can attempt direct connections to already-paired peers or peers on the same LAN. When that fails, it must report that the peer is unreachable instead of silently routing data through a server.

### GitHub storage boundary

GitHub Stores:
- signed public releases, source code, checksums, model manifests, licenses and small public metadata.

GitHub Does Not Store:
- user prompts, private chat content, per-user job queues, private peer tokens, generated personal videos, or private task results.

For GitHub Free, regular Git objects above 100 MiB are blocked; Git LFS has plan-specific quotas; GitHub Release assets allow each individual file under 2 GiB and currently document no aggregate release size/bandwidth cap. These are service limits, not an unlimited private object store. Keep models as immutable release assets when the model license allows redistribution, and verify checksums before desktop workers install them. GitHub Actions artifact storage is a separate, small quota and must not be used as long-term model storage.

Official references:
- https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-large-files-on-github
- https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage
- https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases
- https://docs.github.com/en/actions/reference/limits


## Product decision: no user-device compute

**Binding requirement:** Android phones, tablets and users' personal computers must not perform FireMind inference, model execution, video generation, Blender rendering, relay work or background P2P compute. The peer-compute worker design described earlier is superseded as a product direction and must not be enabled by default.

### Required architecture

- User devices are thin clients only: interface, request composition, small metadata, streaming playback.
- GitHub distributes source, app releases, signed manifests, model metadata, checksums and legally redistributable public model assets. It is not the inference runtime or private job database.
- Actual AI inference and media rendering must run on infrastructure operated by an external cloud/inference provider.
- The provider's compute machines are not the user's devices. However, they are still remote servers, even if FireMind does not own or administer them.
- Private prompts/results must go only to a reviewed provider endpoint under an explicit privacy policy. Do not send private user data to GitHub repositories, Issues, Actions logs or public artifacts.
- No provider credential may be embedded in the Android APK or committed to GitHub. A secure credential-holding gateway is normally required; that gateway is itself a small server/service. If the project refuses all servers and refuses peer compute, authenticated private remote inference cannot be safely provided.
- If no approved provider or gateway is configured, the app must clearly show that cloud generation is unavailable. Never silently fall back to on-device or peer compute.

### P2P scope

P2P may be used only for optional direct transfer between devices that the user explicitly pairs (for example, sharing a finished file). It must not be used to recruit devices as workers, execute inference, render video, or relay other users' compute jobs. Default Android background activity is disabled.

### GitHub Actions is not the production inference backend

GitHub Actions runners are temporary workflow machines. GitHub documents a six-hour maximum per GitHub-hosted job; runner instances are created for jobs and decommissioned afterwards. Actions is appropriate for CI, tests, packaging and scheduled maintenance—not an always-available interactive inference API. Do not implement the app's live inference endpoint using Actions workflows.

Official references:
- https://docs.github.com/en/actions/reference/limits
- https://docs.github.com/en/actions/reference/runners/github-hosted-runners
