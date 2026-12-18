# FireMind Cloud — no-device-compute mode

This is a managed serverless inference gateway using Cloudflare Workers AI. There is no FireMind-owned VPS and no inference on Android. Cloudflare runs the model remotely; the phone sends text and displays the response.

## Current scope

- Chat: Google Gemma 4 26B A4B through Cloudflare Workers AI.
- Phone: client only. It does not download model weights, run llama.cpp, Blender or P2P worker tasks.
- Images and video: disabled in this first safe prototype. A text-to-image model exists in the Cloudflare catalog, but general image outputs are not enabled until FireMind's independent visual safety review exists. This Worker AI catalogue does not provide the old FireMotion Blender rendering pipeline.
- 3D animation: Blockbench remains a local editor; actual AI animation generation is not available in this configuration.

## Free limits

Cloudflare Workers AI currently includes **10,000 Neurons per day** on Workers Free. The allocation is shared across the account and resets at 00:00 UTC. Requests stop when the allowance is exhausted on the Free plan. Some models require a paid Workers plan; this worker selects Gemma 4, which Cloudflare's model availability notice lists among models accessible on Workers Free.

The free allocation is not unlimited, not guaranteed capacity, and not a per-user quota. Do not enable a paid plan or add prepaid credits just to avoid the limit.

References:
- https://developers.cloudflare.com/workers-ai/platform/pricing/
- https://developers.cloudflare.com/workers-ai/limits/
- https://developers.cloudflare.com/workers-ai/models/gemma-4-26b-a4b-it/
- https://developers.cloudflare.com/changelog/post/2026-07-28-models-require-workers-paid/

## Adult-operated deployment

A responsible adult should own the Cloudflare account and review privacy, access and billing settings. Do not send passwords, account tokens or billing details in chat.

1. Install Node.js LTS on a trusted computer and open this directory.
2. Run `npm install`.
3. Run `npx wrangler login` and authorize the adult-owned Cloudflare account.
4. Configure the AI binding in `wrangler.toml` (already included).
5. Create a long random access secret and upload it with:
   `npx wrangler secret put FIREMIND_ACCESS_TOKEN`
6. Deploy with `npx wrangler deploy`.
7. Set the resulting `https://firemind-cloud.<account>.workers.dev` URL in the Android app. Enter the same access secret in the app's API-key field. The app keeps that key in memory only; it is not included in the APK.
8. Keep the account on the Free plan; do not enable paid billing or prepaid credits.

The access secret is a shared private-test key, not a production multi-user authentication system. Do not distribute this endpoint publicly. The configured rate limiter is approximate, per Cloudflare location, and not a strong identity or cost-control system.

## Data handling

The prompt and chat context are transmitted to Cloudflare to perform inference. The Worker does not write prompts or responses to storage or log their contents. The Gemma model page currently labels the model Zero Data Retention, but the account operator should still review Cloudflare's current service/privacy terms before using real personal information. Do not send personal secrets or private information.

## Why GitHub Actions is not the inference backend

GitHub Actions is for building, testing, deploying and publishing this repository. GitHub's additional product terms prohibit using Actions as a serverless application/service or CDN. See https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features.

## API routes

- `GET /health`
- `GET /v1/models`
- `GET /v1/usage`
- `POST /v1/chat/completions`

Image, video and FireMotion routes intentionally fail closed.
