"""Import a FireMotion BVH clip into the current Blender file.

Run from a terminal:
  blender --python import_firemind_bvh.py -- path/to/FireMotion-clip.bvh [output.blend]

Blender's BVH importer extension (io_anim_bvh) must be installed/enabled.
This imports a skeleton/action only; it does not retarget onto an arbitrary mesh.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import bpy


def arguments() -> list[str]:
    return sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def main() -> None:
    args = arguments()
    if not args:
        raise SystemExit("Pass a .bvh file path after --.")

    source = Path(args[0]).expanduser().resolve()
    if not source.is_file() or source.suffix.lower() != ".bvh":
        raise SystemExit("The input must be an existing .bvh file.")
    if source.stat().st_size <= 0 or source.stat().st_size > 24 * 1024 * 1024:
        raise SystemExit("The BVH file is empty or larger than the FireMotion file limit.")

    sample = source.read_bytes()[:200_000].lstrip()
    if not sample.startswith(b"HIERARCHY") or b"MOTION" not in sample:
        raise SystemExit("The file does not look like a valid BVH hierarchy/motion file.")

    try:
        bpy.ops.import_anim.bvh(filepath=str(source))
    except Exception as exc:
        raise SystemExit(
            "Blender BVH importer is unavailable. Enable/install the io_anim_bvh extension, then retry."
        ) from exc

    armatures = [obj for obj in bpy.context.scene.objects if obj.type == "ARMATURE"]
    if not armatures:
        raise SystemExit("No armature was created by Blender's BVH importer.")

    imported = armatures[-1]
    imported.name = "FireMotion_Kimodo_" + source.stem[:48]
    if len(args) > 1:
        target = Path(args[1]).expanduser().resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=str(target))

    print("FireMotion BVH imported:", str(source))
    print("Armature:", imported.name)
    print("Next step: retarget the action to the intended character rig and review foot contact, timing, and transitions.")


if __name__ == "__main__":
    main()
