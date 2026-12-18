# Security Core Status

## Implemented

- 45 separate deterministic safety rules FM01–FM45.
- Shared user-input screening for Fire 1 and generation prompts.
- Fire 1 response screening before returning text.
- Screening of every client-supplied chat-history entry, regardless of whether the client labels it user or assistant.
- Supplemental teen-safety restrictions for explicit sexual content, sexual exploitation, graphic violence, self-harm, dangerous challenges, deepfakes/identity impersonation, weapon/explosive generation, substance promotion and extremist recruitment/propaganda.
- Supportive crisis-disclosure response.
- Authenticated API, HMAC-derived installation quota identity, request throttling, request-size limits, output-size limits and no-store response headers.
- FireMotion fixed scene/action/environment allowlist; no uploaded images, videos, external models or executable user/Blender scripts. Screened plain-text screenplay dialogue may be rendered only as bounded captions.
- FireMotion Blender subprocess runs with a restricted environment that does not inherit API secrets, a single-job lock, timeout and temporary-directory cleanup.
- MP4 output validation with ffprobe: one H.264 video stream, 1280×720, 24 fps, bounded duration and size.
- Exact file-list validation for editable project ZIPs.

## Limits and deliberate disablement

The 45 checks are deterministic regex/heuristic prefilters, not AI classifiers or a guarantee of safety. They may miss paraphrases or over-block.

Arbitrary visual generation is not implemented. Standalone image and hosted video providers remain disabled. FireMotion's renderer avoids arbitrary visual inputs by only generating a constrained scene from built-in primitives and a fixed neutral action list. This is not a general-purpose visual moderation model and does not certify third-party media.

The six external safety-model slots remain disabled. No user prompts are silently sent to external moderation services.

The backend release gate remains closed in production. Do not remove it or expose development mode publicly to make a demo work. An adult project operator must review deployment, logs, access control, data retention and privacy before production activation.

See SHARED_SAFETY_PIPELINE.md and PRE_RELEASE_CHECKLIST.md.
