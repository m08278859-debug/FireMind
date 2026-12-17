# FireMotion cloud studio

FireMotion is the hosted 3D motion/video subsystem in the Android app. It does not replace Fire 1 and does not download the animation model weights to the phone. The Android app sends prompts to the FireMind API.

## Models

### Kimodo text-to-motion
- Provider model: \`sprited/kimodo\` on Replicate.
- Pinned version: \`17111248e89aa145d768cc1e5f7baae228f69d854b996b860becfee287379545\`.
- Exports: GLB and BVH.
- Generates skeletal motion, not a fully modeled/textured character or finished film.

### Uthana Diffusion v2 (optional, paid)
- Model: \`uthana/text-to-motion-diffusion-v2\` on Replicate.
- Outputs: GLB or FBX with a rigged biped character.
- Produces body motion only; no facial animation or scene physics.
- Disabled by default; enabling it requires a responsible adult server operator to review current terms and cost.

### Wan 2.2 video
- Provider: Hugging Face Inference Providers.
- Output: MP4 video, not editable keyframes or a Blender scene.

## Shared safety pipeline

All universal-text, Kimodo, Uthana, Wan, and image-generation prompts pass the same FM01–FM45 deterministic local rules. Supplemental age-appropriate restrictions also block explicit sexual content, sexual exploitation, graphic violence, self-harm instructions/depictions, dangerous challenges, deepfakes, weapon/explosive generation, substance promotion, and extremist recruitment/propaganda. The universal text model's response is checked again before it reaches the app.

**Generated-media safety limitation:** prompt screening cannot inspect the actual pixels or animation stored in generated files. FireMind does not yet have an independently validated visual moderation model. Consequently all image, video and 3D animation endpoints fail closed and do not return generated files until visual moderation is implemented and tested. A provider's own filters, output filenames, MIME types and file signatures are not sufficient proof that the content is safe.

## Server and provider security
- Provider tokens remain server-side only; never embed them in the APK or commit them to Git.
- Hosted providers may process prompts and metadata under their own terms. Do not claim that external providers cannot see prompts.
- Request limits, quotas, output bounds, URL allowlists and file-signature checks are defense-in-depth, not a content-safety guarantee.
- The production release gate remains closed pending privacy, provider-terms, security, deployment and adult-owner review.

## Known capability limits
- Kimodo and Uthana create skeletal/rigged motion, not finished cinematic scenes or guaranteed professional animation.
- Blender can import GLB/BVH/FBX, but retargeting and cleanup still need review.
- Blockbench is an editor; automatic arbitrary-rig retargeting is not implemented.
- Direct Source Filmmaker project export is not implemented.
