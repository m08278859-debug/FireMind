# FireMind on Oracle Cloud Always Free

This is the prepared deployment path for the current Fire 1 GGUF model.

## Why this host

Oracle's Always Free Ampere A1 allocation can provide up to 2 OCPUs and 12 GB RAM, enough to try this 0.5B Q4 GGUF model with a modest context. It is not an unlimited or production SLA service: capacity may be unavailable, and Oracle may reclaim instances that meet its idle-instance criteria. See the official links in the root `HOSTING_OPTIONS.md`.

**An adult account holder must create and manage the Oracle tenancy.** Signup requires accurate account details and a payment card for identity verification. Do not borrow card details, create multiple accounts, falsify information, or share credentials in chat. The account holder must review current terms and confirm that the resource is Always Free before launch.

## Instance settings

In Oracle Cloud Console, the account holder should:

1. Create a VM in the tenancy's home region.
2. Select an Ubuntu 24.04 ARM64 image marked Always Free eligible.
3. Select VM.Standard.A1.Flex with 2 OCPUs and 12 GB RAM, and a 50 GB boot volume. Do not add paid resources.
4. Create or select a public subnet and assign a public IPv4 address.
5. Add ingress rules to the VCN security list or network security group:
   - TCP 22 only from the administrator's own IP address;
   - TCP 80 from the internet (needed for Let's Encrypt HTTP validation and redirect);
   - TCP 443 from the internet (FireMind HTTPS API).
6. In Advanced Options → Initialization Script, paste the complete contents of `cloud-init.yaml` from this folder as user data.
7. At launch, download/store the SSH private key securely. Never upload it to GitHub or send it in chat.

## What the bootstrap does

- Installs Docker and the Compose plugin.
- Downloads the public GGUF from Fire100/Fire_1 into a persistent Docker volume.
- Runs the official multi-architecture `ghcr.io/ggml-org/llama.cpp:server` image and the FireMind FastAPI gateway.
- Binds the API gateway only to localhost; it is not exposed directly to the internet.
- Uses Nginx as the public HTTPS reverse proxy.
- Requests a Let's Encrypt short-lived certificate for the VM's public IP with Certbot 5.4+, then checks renewal hourly. The certificate is reloaded automatically after renewal.
- Generates a 256-bit API key on the server and writes connection details to `/root/firemind-connection.txt` with root-only file permissions.
- Opens the Ubuntu host firewall for SSH, HTTP and HTTPS.

Let's Encrypt IP certificates are short-lived (about 160 hours); automated renewal is therefore essential. Certbot currently obtains these certificates; this script configures Nginx to use them and reloads Nginx after renewal.

## After the VM starts

The adult account holder can use SSH to read the private connection information:

```bash
sudo cat /root/firemind-connection.txt
```

Enter the endpoint and API key in FireMind app → Settings. Do not post the API key publicly. Check model startup:

```bash
cd /opt/firemind
sudo docker compose ps
sudo docker compose logs --tail=100 model-download llama gateway
```

The first model download may take several minutes. If downloading fails, check whether the Hugging Face repository and GGUF file are public and whether the filename in `.env` matches the file exactly.

## Important boundaries

- This repository cannot create an Oracle account, accept Oracle's contract, complete identity/card verification, or accept any paid upgrade.
- Never click an upgrade to Pay As You Go for this deployment. The bootstrap is intended only for Always Free resources.
- Oracle's 2 OCPU / 12 GB free allocation is finite, and idle instances can be reclaimed. It is not guaranteed uptime or unlimited compute.
- Do not use the service for private or sensitive user data until privacy, security, retention, and legal requirements are completed.
- The current model is Qwen2.5-Coder-0.5B-Instruct, not a fully trained general-purpose FireMind foundation model.
