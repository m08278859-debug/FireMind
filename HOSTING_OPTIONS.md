# FireMind hosting: free-tier reality check

Checked on 2026-12-17 against provider documentation.

## Conclusion

There is no verified provider offering unlimited, permanent, production-grade compute for a public LLM API at zero cost. Free tiers have fixed compute quotas, daily inference quotas, usage policies, capacity constraints, or reclamation.

## Closest fit for the current Fire 1 GGUF

**Oracle Cloud Always Free Ampere A1** is the closest option for self-hosting this repository's GGUF model:
- up to 2 OCPUs and 12 GB RAM in the Always Free allocation;
- the allowance is time-unlimited while the account and service remain eligible;
- ARM64 is supported by the upstream llama.cpp server Docker image.

This is not unlimited compute or a service guarantee:
- the instance has fixed CPU/RAM/storage allocations;
- Oracle documents possible temporary capacity shortages;
- idle Always Free instances can be reclaimed;
- account signup requires identity/contact and credit/debit-card verification. A responsible account holder must review and accept the provider's current terms and billing setup. Never put card details, passwords, or cloud credentials in this repository or in chat.

## Alternatives checked

- **Hugging Face Spaces:** public documentation says dynamic Gradio/Docker Spaces require a paid plan for personal accounts; static Spaces are free but cannot run the model server. ZeroGPU is a separate limited demo allocation, not unlimited dedicated compute.
- **Google Colab:** free sessions are non-guaranteed and limited; Google's policy specifically prohibits using free managed runtimes primarily as a web UI or content-generation service.
- **Cloudflare Workers AI:** free allocation is 10,000 Neurons per day; usage beyond that requires a paid plan. It serves Cloudflare's model catalogue, not this custom GGUF file as a self-hosted model.

## Current deployment state

- Android debug APK builds successfully through GitHub Actions.
- FastAPI gateway and llama.cpp Docker configuration are committed.
- **No cloud VM has been provisioned and no public inference endpoint exists.**
- The Android app must not be presented as a working AI service until the endpoint is provisioned and tested over HTTPS.
- Do not use free notebook sessions, proxies, multiple accounts, or other workarounds to evade provider limits.

## Official documentation

- Oracle Always Free resources: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- Oracle Free Tier and identity verification: https://www.oracle.com/cloud/free/
- Hugging Face Spaces: https://huggingface.co/docs/hub/en/spaces-overview
- Google Colab FAQ and restrictions: https://research.google.com/colaboratory/faq.html
- Cloudflare Workers AI pricing: https://developers.cloudflare.com/workers-ai/platform/pricing/
- llama.cpp Docker platforms and server image: https://github.com/ggml-org/llama.cpp/blob/master/docs/docker.md
