# Shared FireMind safety pipeline

## Text and prompt checks

All user chat messages and all client-supplied chat history entries pass through the original 45 deterministic FM01–FM45 checks. Fire 1 output is checked again before it is returned. Generation requests also pass through these 45 checks and the supplemental age-appropriate rules in backend/safety_pipeline.py.

The 45 checks are deterministic regex/heuristic filters. They are not 45 independent ML classifiers, do not guarantee that every harmful paraphrase will be caught, and may over-block benign text.

## FireMotion constrained-output safety

FireMotion is not a general-purpose prompt-to-anything image or video provider. It accepts plain-text screenplay input (up to 8000 characters) and maps it to a bounded storyboard of up to 24 shots:
- Screenplay scene headings, action descriptions and character dialogue are parsed as data; no code is executed.
- Each shot receives a built-in action, environment, expression, camera framing and duration.
- Timeline markers switch between per-shot virtual cameras; built-in low-poly set dressing is available for forest, city, lab, village, cave and space.
- Screened dialogue may be displayed as bounded subtitle captions.
- Fixed original stylized mascot, materials, lights, set pieces and typography.
- No image/video/model uploads, no arbitrary 3D assets, no executable user/Blender scripts or external URLs.

The renderer produces the scene itself using Blender. It does not forward prompts to a paid external model provider. A global render lock permits one Blender job at a time; the subprocess has a timeout and uses a restricted environment that does not inherit FireMind API secrets.

After rendering, ffprobe verifies a single H.264 video stream, 1280×720 resolution, 24 fps, bounded duration and file size. Project ZIP output is checked against an exact allowed file list. Temporary workspaces are removed after the response.

This is constrained generation by an allowlisted template system, not an independent AI visual-moderation classifier. The system cannot make claims about arbitrary imported or third-party visual files because those inputs are not accepted. Standalone image generation and arbitrary hosted video generation remain disabled.

## Crisis and age-appropriate handling

Supplemental rules block explicit sexual content, sexual exploitation, graphic violence, self-harm instructions/depictions, dangerous challenges, deepfake/identity impersonation, weapons/explosives, substance promotion and extremist recruitment/propaganda. Direct crisis disclosures receive a supportive response that encourages contact with a trusted adult and local emergency services for immediate danger.

## No silent third-party moderation

The six external safety-model slots remain disabled. No prompts are silently forwarded to additional moderation providers. FireMotion has no Replicate or Hugging Face Inference Providers integration and no paid provider token.

## Release boundary

Production inference remains disabled until the responsible adult project operator completes server, privacy, access-control and security review. Development mode must remain bound to localhost. See SECURITY_CORE_STATUS.md, DATA_LIFECYCLE.md and PRE_RELEASE_CHECKLIST.md.
