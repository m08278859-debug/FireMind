# Blender helper for FireMotion

`import_firemind_bvh.py` imports a FireMotion BVH animation into Blender using Blender's BVH importer.

1. Enable/install Blender's `io_anim_bvh` importer extension.
2. Run `blender --python tools/blender/import_firemind_bvh.py -- path/to/FireMotion-clip.bvh [output.blend]`.
3. Retarget the imported armature/action to the intended character and inspect the result.

This helper imports the source skeleton and animation only. It does not automatically retarget every custom rig, create facial animation, fix contacts, or render a finished scene.
