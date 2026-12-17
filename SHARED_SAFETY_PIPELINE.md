# FireMind — shared safety pipeline

## What runs on each model

| Model family | Input protection | Output protection |
|---|---|---|
| Universal Fire 1 text model | FM01–FM45 + supplemental age-appropriate rules | FM01–FM45 + supplemental rules |
| Kimodo 3D motion | Same shared rules + neutral-motion restrictions | Binary output blocked until visual review exists |
| Uthana 3D motion | Same shared rules + neutral-motion restrictions | Binary output blocked until visual review exists |
| Wan video | Same shared rules + video restrictions | Binary output blocked until visual review exists |
| Image generator | Same shared rules + image restrictions | Binary output blocked until visual review exists |

## Rules

The existing 45 deterministic local rules FM01–FM45 are preserved. Supplemental age-appropriate rules additionally block explicit sexual content, sexual exploitation of minors, graphic violence, self-harm instructions or depictions, dangerous challenges, deepfakes and identity impersonation, weapon/explosive generation, substance promotion, and extremist recruitment/propaganda.

The user request and model response of the universal text route are screened. All generation prompts share inspect_generation_prompt. Direct media and motion adapter entry points also enforce the shared gate, so they cannot bypass the API route.

## Fail-closed visual safety

Text checks do not inspect the actual generated pixels, animation frames, 3D textures, or files. FireMind does not yet include a validated visual moderation model. Therefore generated image, video, and 3D animation bytes are not returned. Both API routes and provider adapter functions fail closed until a visual moderation system has been implemented and independently tested.

A provider's internal moderation, MIME type, filename, and valid file signature are not treated as sufficient safety review. Do not open the gate using only an environment variable or an operator toggle.

## Known limitations

- FM01–FM45 are regex heuristics, not independent neural classifiers.
- Filters can miss paraphrases, obfuscation, unseen languages, and new abuse patterns.
- Supplemental restrictions also use deterministic patterns and can over-block harmless requests.
- No external safety-model provider is enabled.
- This is not a certification or legal-compliance guarantee.


A separate crisis-support detection responds supportively to direct user disclosures that they may be unsafe, encourages contacting a trusted adult immediately, and points to local emergency services when there is immediate danger. It does not provide self-harm methods or descriptions.
