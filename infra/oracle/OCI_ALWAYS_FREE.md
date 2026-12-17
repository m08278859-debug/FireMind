# FireMind on Oracle Cloud Always Free (ARM64)

This is a **private first-install setup**, not a public launch. The bootstrap binds the API gateway to `127.0.0.1:8000`, does not open internet-facing API ports, generates server-side secrets locally, and keeps the production inference gate closed.

## Actual Always Free limits

Oracle's current Always Free documentation lists the Ampere A1 allowance as:

- **2 OCPU and 12 GB RAM total** for an Always Free tenancy (not 4 OCPU / 24 GB).
- **200 GB total Block Volume storage**, including boot volumes.
- 1,500 OCPU-hours and 9,000 GB-hours per month.
- The resources must be created in the tenancy's home region and shown as Always Free eligible in the console.

Oracle may reclaim idle Always Free compute instances. For an A1 instance, Oracle's documented idle test is evaluated over a 7-day period and includes CPU, network, and memory utilization thresholds. Free capacity may also be unavailable in a region at the time of creation. This is therefore **not a promise of permanent uptime**.

Official details: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm

## 1. Create the VM in OCI

An adult account owner should perform account setup and review the billing/identity screens. Do not send account passwords, card details, SSH private keys, or cloud credentials in chat or commit them to GitHub.

In the Oracle Cloud console:

1. Select the tenancy's **home region**.
2. Create a Compute VM using an **Always Free eligible** Ubuntu Server 24.04 ARM64/AArch64 image.
3. Select **VM.Standard.A1.Flex (Ampere A1)** and allocate no more than **2 OCPU and 12 GB memory total**.
4. Use a boot volume around 100 GB, while keeping all boot and block volumes together within the 200 GB free quota.
5. Add an SSH public key. Keep the corresponding private key private.
6. In the VCN security list or Network Security Group, allow SSH (TCP 22) only from the administrator's network. Do **not** add public ingress rules for TCP 8000 or 8080. Do not publish HTTP/HTTPS until a responsible adult has completed the separate TLS and privacy review.

If OCI reports insufficient host capacity, do not select a paid shape or larger quota to work around it. The free A1 capacity may simply be unavailable in that region.

## 2. Install FireMind

After an adult account owner has created the VM and the administrator has connected over SSH:

```bash
git clone --branch feature/firemind-cloud-animation-suite \
  https://github.com/m08278859-debug/FireMind.git
cd FireMind
sudo bash infra/oracle/bootstrap-ubuntu-arm64.sh
```

The script verifies Ubuntu 24.04 + ARM64 and the expected branch, installs Docker Engine/Compose, creates a private `.env` with random secrets if needed, checks that the Compose gateway is loopback-bound, then builds and starts the existing FireMind stack.

The first startup downloads the configured public Fire 1 GGUF model and builds the backend image. The backend image includes Blender, ffmpeg/ffprobe and the pinned SprongMotion CPU runtime. The image/model build is CPU-only; no GPU is included in this Always Free shape.

## 3. Check the private gateway

On the VM:

```bash
curl http://127.0.0.1:8000/
docker compose ps
docker compose logs --tail=80 gateway
```

The API remains private to the VM. The Android app requires an HTTPS endpoint, so it will not be able to use this private localhost endpoint directly.

## Important limits and release gate

- A1 has only 2 OCPU. Blender rendering and Fire 1 inference share those CPU resources; generation may be slow. This is a small test server, not a powerful animation workstation.
- Docker/Blender/SprongMotion ARM64 compatibility is plausible based on their published ARM64/Linux support, but this exact full stack must still be verified on a real A1 VM. The existing CI Docker smoke test ran on GitHub Actions, not on Oracle A1 hardware.
- The server's durable data is stored in Docker volumes on its boot disk. Keep enough free disk space and maintain backups before storing important work.
- The bootstrap does **not** configure a public reverse proxy, domain, TLS certificate, public DNS, or Android endpoint. That needs a separate adult-operated review before any public access.
- `PUBLIC_INFERENCE_APPROVED=False` remains unchanged. Do not disable it to make a public demo work.
- The 45 FM01–FM45 checks are deterministic heuristics, not 45 AI models and not a guarantee of safety. See `PRE_RELEASE_CHECKLIST.md`.
- Always Free is subject to Oracle's published limits and idle reclamation policy; do not assume guaranteed 24/7 availability.

## Updating the deployment

Only after reviewing the changes on the feature branch:

```bash
git pull --ff-only
sudo docker compose up -d --build
```

Keep `.env` private; it is ignored by Git. Never paste its contents into an issue, pull request, or chat.
