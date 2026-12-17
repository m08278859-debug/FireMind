# FireMind hosting: free-tier reality check

Checked on 2026-12-17 against provider documentation.

## Selected deployment target

**Oracle Cloud Always Free Ampere A1** is the closest fit for running the project's own GGUF model without putting the weights in the Android APK:
- up to 2 OCPUs and 12 GB RAM in the Always Free allocation;
- ARM64 is supported by the upstream llama.cpp server Docker image;
- enough resources to attempt the Qwen2.5-Coder-0.5B Q4_K_M model with a modest context, subject to runtime overhead and provider capacity.

This is not an unlimited compute guarantee:
- CPU, memory, and storage have fixed ceilings;
- Oracle documents temporary host-capacity shortages;
- idle A1 instances can be reclaimed when CPU, network, and memory utilization remain below Oracle's stated thresholds over a 7-day period;
- signup requires accurate account information and a payment card for identity verification;
- Always Free has no service-level agreement.
- A responsible adult account holder must review the service agreement and billing terms. Do not falsify age or billing details, share payment-card details in chat, or create multiple accounts.

## Why the other options were not selected

- **Hugging Face Spaces:** useful for demos, but free static hosting cannot run the model server, and dynamic services have plan/runtime restrictions.
- **Google Colab:** free sessions are non-guaranteed and limited to at most 12 hours; managed runtimes prohibit using them as general-purpose file hosting or web services unrelated to interactive compute.
- **Cloudflare Workers AI:** free allocation is 10,000 Neurons per day; it runs Cloudflare's catalogue rather than this repository's custom GGUF.
- **Render free web services:** only 512 MB RAM, sleep after 15 minutes without traffic, and are explicitly intended for testing/hobby previews rather than production. The current model file alone is roughly 0.5 GB, before runtime memory.

## Deployment preparation

- Android debug APK builds successfully through GitHub Actions.
- FastAPI gateway and llama.cpp Docker configuration are committed.
- Oracle cloud-init/bootstrap scripts are in `infra/oracle/`.
- Nginx is configured to proxy HTTPS to a localhost-only gateway.
- Let's Encrypt supports short-lived IP-address certificates; Certbot 5.4+ can request them, and the bootstrap schedules automatic renewal.
- **No Oracle VM has been provisioned and no public inference endpoint exists.** Account creation, identity verification, and provisioning must be completed by the adult owner of the cloud account.

## Official documentation

- Oracle Always Free resources: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- Oracle Free Tier and identity verification: https://www.oracle.com/cloud/free/faq/
- Oracle terms: https://www.oracle.com/europe/legal/terms/
- Hugging Face Spaces: https://huggingface.co/docs/hub/en/spaces-overview
- Google Colab FAQ and restrictions: https://research.google.com/colaboratory/faq.html
- Cloudflare Workers AI pricing: https://developers.cloudflare.com/workers-ai/platform/pricing/
- Render free service limitations: https://render.com/docs/free
- llama.cpp multi-architecture Docker images: https://github.com/ggml-org/llama.cpp/blob/master/docs/docker.md
- Let's Encrypt IP certificates: https://letsencrypt.org/2026/01/15/6day-and-ip-general-availability
- Certbot IP address support: https://letsencrypt.org/2026/03/11/shorter-certs-certbot
