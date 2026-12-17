# FireMotion — бесплатная самохостящаяся 3D-студия

FireMotion is the only animation product shown to the user. It runs a constrained procedural 3D scene builder on the FireMind backend using Blender Eevee. The Android app only sends a prompt and downloads the finished file; animation rendering does not run on the phone and does not use other user devices.

## No paid inference providers

The Replicate Kimodo and Uthana adapters and the Hugging Face Inference Providers video route have been retired. FireMotion does not require REPLICATE_API_TOKEN, HF_TOKEN, provider credits, or paid model endpoints. There are no paid model toggles in Docker Compose or the Android studio.

Blender and ffmpeg are free software. This removes per-request AI-provider charges, but the server still uses CPU, memory, electricity, storage, and network bandwidth. Server hosting may have a cost.

## What it creates

The renderer constructs an original stylized mascot with a simple armature, materials, face, clothing and a fixed studio stage. It adds three-point lighting, neon accents, a camera move, a title card, smooth keyframed body motion, periodic eye blinks and speaking-like mouth motion during presentation gestures.

Built-in scene presets: studio, gaming, podcast, stage and outdoor.
Built-in neutral actions: presenting, greeting/waving, walking, dancing, nodding, turning and clapping. Up to four recognized actions can be sequenced in one clip.

Exports:
- MP4: 1280×720, 24 fps, 2–8 seconds.
- Project ZIP: MP4 + editable Blender scene project + storyboard JSON + readme.

## Long-form projects — current status

The current API still supports only 2–8 second clips. A 30-hour final animation is **not implemented yet**. It cannot be enabled by changing the duration slider: it needs a persistent background job queue, scene-by-scene generation, restart/resume support, storage quotas, and authenticated streaming downloads for multi-gigabyte results. Until those parts exist, requests longer than 8 seconds must remain rejected.

A 30-hour video at 24 fps contains 2,592,000 frames. It must be treated as a long-form project assembled from many shots, not as one model call.

## Three-model local AI design — not connected yet

The following open-weight models are candidates for the single FireMotion pipeline. They are **not loaded or called by the current build**:

1. **Qwen2.5-0.5B-Instruct** — storyboard, shot descriptions and prompt structuring. The model card lists Apache-2.0.
2. **Wan2.1-T2V-1.3B** — generation of short video/motion segments. The model card lists Apache-2.0 and reports about 8.19 GB of VRAM; its example benchmark is around four minutes for a five-second 480p clip on an RTX 4090.
3. **LivePortrait** — facial expression and head-motion transfer for an original FireMotion character. Its public model card lists MIT, but the upstream project warns that bundled InsightFace detection models are restricted to non-commercial research; the integration must use a separately licensed detector or exclude those weights before release.

This stack still needs a tested local GPU runtime and model-download/cache management. It does not use Hugging Face Inference Providers or paid inference APIs. At the published Wan benchmark, 30 hours of unique five-second shots would amount to roughly 60 days of continuous RTX 4090 generation, before retries, facial processing and editing. Actual speed varies by hardware and settings.

The current Blender character now has procedural eye blinks and speaking-like mouth motion. This is not audio-synchronized lip-sync and is separate from the not-yet-connected LivePortrait stage.

The renderer never imports user images, videos, external models, arbitrary Blender scripts, fonts supplied by users, or arbitrary titles. User text is only used to choose from the fixed safe scene/action lists; it is not copied into the rendered video.

## Important quality boundaries

This is a procedural 3D motion-graphics starter engine, not a generative AI animator or a replacement for a professional animator. It creates one reusable stylized character and a small set of safe gestures and scenes. It does not create custom realistic characters, detailed skin/clothing textures, lip-sync, facial acting, speech, music, complex object interaction, physics, multi-character acting, arbitrary environments, or Source Filmmaker projects. It cannot promise professional blogger-quality output for every idea.

The included ZIP contains an editable Blender project so the scene, camera, lights, materials and keyframes can be refined in desktop Blender.

## Server requirements

The backend Docker image installs Blender (background/Eevee renderer), ffmpeg (MP4 output), ffprobe (file validation) and DejaVu system fonts.

GET /v1/animation/models reports whether Blender and ffprobe are installed. POST /v1/animation/generate accepts model=firemotion, output_format=mp4 or project-zip, and a duration between 2 and 8 seconds.

Rendering is limited to one concurrent Blender process, four render threads, a 10-minute process timeout, 48 MB result files and two requests per minute per app installation. Temporary scene files are removed after the response.

## Safety design

Every original user prompt is checked by the 45 deterministic FM01–FM45 filters and additional age-appropriate restrictions. The scene planner has a strict allowlist of neutral gestures and presets. It accepts no file uploads, arbitrary scripts, external assets, real-person photos, or arbitrary on-screen text. Unrecognized or blocked requests do not reach Blender.

After rendering, ffprobe verifies that the output is a single H.264 video stream at 1280×720 and 24 fps, with a bounded duration and file size. The project ZIP is checked for its exact expected file list.

This is constrained-output safety, not a general-purpose visual moderation model. Arbitrary image/video providers remain disabled; no claim is made that the 45 text rules alone can inspect arbitrary generated pixels or guarantee the safety of unknown third-party files. The universal text model's responses continue to pass through the shared output filter.

## Privacy and release state

FireMotion sends prompts only to the configured self-hosted FireMind backend; no inference provider receives them. The backend does not intentionally persist prompts or outputs, and temporary files are cleaned up after each request. The server operator must still review reverse-proxy, host and container logs, backups, access control, and retention.

The production inference gate remains closed until the responsible adult project operator completes deployment, privacy and security review. Keep development mode bound to localhost only; never expose it publicly.
