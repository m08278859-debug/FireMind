"""Build native, editable Blockbench .bbmodel projects from Blender motion samples.

The exported model is a lightweight voxel character rig for editing in Blockbench.
The full scene, original meshes, cameras, lights and final animation remain in Blender.
Only validated numeric transforms are accepted; no executable scripts or assets are loaded.
"""
from __future__ import annotations

import base64
import json
import math
import struct
import uuid
import zlib
from pathlib import Path
from typing import Any

FORMAT_VERSION = "5.0"
MODEL_FORMAT = "free"
MAX_ANIMATION_SECONDS = 60.0
MAX_SAMPLES = 721
UNIT_SCALE = 14.5
NAMESPACE = uuid.UUID("f4d0f7a4-c4b7-5ac8-a91c-6b1f8d7a4e02")

BONES = (
    "root",
    "spine",
    "head",
    "upper_arm.L",
    "lower_arm.L",
    "upper_arm.R",
    "lower_arm.R",
    "upper_leg.L",
    "lower_leg.L",
    "upper_leg.R",
    "lower_leg.R",
)

PARENTS = {
    "root": None,
    "spine": "root",
    "head": "spine",
    "upper_arm.L": "spine",
    "lower_arm.L": "upper_arm.L",
    "upper_arm.R": "spine",
    "lower_arm.R": "upper_arm.R",
    "upper_leg.L": "root",
    "lower_leg.L": "upper_leg.L",
    "upper_leg.R": "root",
    "lower_leg.R": "upper_leg.R",
}

# Blockbench UV atlas: 4 columns x 2 rows, each tile 16x16 pixels.
PALETTE = (
    ("skin", (202, 151, 112)),
    ("hair", (48, 34, 31)),
    ("jacket", (37, 91, 157)),
    ("pants", (42, 48, 62)),
    ("shoes", (25, 30, 38)),
    ("eyes", (100, 220, 232)),
    ("accent", (238, 181, 75)),
    ("metal", (128, 145, 162)),
)

# Each box uses Blockbench's native cube geometry and a matching material tile.
BOXES = {
    "pelvis": ("spine", (-3, 10, -2), (3, 15, 2), "pants"),
    "torso": ("spine", (-4, 14, -2), (4, 24, 2), "jacket"),
    "neck": ("spine", (-1.5, 23, -1.5), (1.5, 26, 1.5), "skin"),
    "head": ("head", (-4, 24, -4), (4, 32, 4), "skin"),
    "hair_cap": ("head", (-4.2, 30, -4.2), (4.2, 33, 4.2), "hair"),
    "eye_left": ("head", (-2.4, 27, 4.01), (-1.0, 28, 4.2), "eyes"),
    "eye_right": ("head", (1.0, 27, 4.01), (2.4, 28, 4.2), "eyes"),
    "badge": ("spine", (-1.0, 18, 2.01), (1.0, 20, 2.2), "accent"),
    "upper_arm_left": ("upper_arm.L", (-7, 15, -2), (-3, 22, 2), "jacket"),
    "forearm_left": ("lower_arm.L", (-7, 7, -2), (-3, 15, 2), "skin"),
    "hand_left": ("lower_arm.L", (-6.5, 5, -2), (-3.5, 8, 2), "skin"),
    "upper_arm_right": ("upper_arm.R", (3, 15, -2), (7, 22, 2), "jacket"),
    "forearm_right": ("lower_arm.R", (3, 7, -2), (7, 15, 2), "skin"),
    "hand_right": ("lower_arm.R", (3.5, 5, -2), (6.5, 8, 2), "skin"),
    "upper_leg_left": ("upper_leg.L", (-4, 5, -2), (0, 12, 2), "pants"),
    "lower_leg_left": ("lower_leg.L", (-4, 0, -2), (0, 6, 2), "pants"),
    "shoe_left": ("lower_leg.L", (-4.5, -1, -3), (0.5, 2, 3), "shoes"),
    "upper_leg_right": ("upper_leg.R", (0, 5, -2), (4, 12, 2), "pants"),
    "lower_leg_right": ("lower_leg.R", (0, 0, -2), (4, 6, 2), "pants"),
    "shoe_right": ("lower_leg.R", (-0.5, -1, -3), (4.5, 2, 3), "shoes"),
}

BOXES_BY_BONE: dict[str, list[str]] = {name: [] for name in BONES}
for _box_name, (_bone_name, *_rest) in BOXES.items():
    BOXES_BY_BONE[_bone_name].append(_box_name)


def _stable_uuid(value: str) -> str:
    return str(uuid.uuid5(NAMESPACE, value))


def _finite_triplet(value: Any, label: str, *, limit: float = 10000.0) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(f"{label} must contain three numeric values")
    result: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise ValueError(f"{label} contains a non-numeric value")
        number = float(item)
        if not math.isfinite(number) or abs(number) > limit:
            raise ValueError(f"{label} contains an out-of-range value")
        result.append(number)
    return result


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def _make_palette_png() -> bytes:
    width, height = 64, 32
    pixels = bytearray(width * height * 3)
    for index, (_name, color) in enumerate(PALETTE):
        tile_x = (index % 4) * 16
        tile_y = (index // 4) * 16
        for y in range(16):
            for x in range(16):
                # Small deterministic pixel-art variation; keeps each palette tile
                # readable while avoiding a completely flat material swatch.
                shade = 0.90 if ((x + 2 * y + index) % 7 == 0) else 1.0
                shade *= 1.06 if (y == 0 or x == 0) else 1.0
                rgb = tuple(max(0, min(255, int(channel * shade))) for channel in color)
                offset = ((tile_y + y) * width + tile_x + x) * 3
                pixels[offset:offset + 3] = bytes(rgb)
    scanlines = b"".join(
        b"\x00" + bytes(pixels[row * width * 3:(row + 1) * width * 3])
        for row in range(height)
    )
    ihdr = struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(scanlines, 9))
        + _png_chunk(b"IEND", b"")
    )


def _bb_point(blender_xyz: list[float] | tuple[float, ...]) -> list[float]:
    x, y, z = blender_xyz
    # Blender Z-up -> Blockbench Y-up, preserving handedness.
    return [round(x * UNIT_SCALE, 4), round(z * UNIT_SCALE, 4), round(-y * UNIT_SCALE, 4)]


def _texture_document() -> dict[str, Any]:
    png = _make_palette_png()
    return {
        "uuid": _stable_uuid("texture:palette"),
        "name": "FireMotion pixel palette",
        "id": "0",
        "path": "",
        "mode": "bitmap",
        "saved": True,
        "internal": True,
        "visible": True,
        "width": 64,
        "height": 32,
        "uv_width": 64,
        "uv_height": 32,
        "file_format": "png",
        "source": "data:image/png;base64," + base64.b64encode(png).decode("ascii"),
    }


def _outliner_node(name: str, children: list[Any]) -> dict[str, Any]:
    return {
        "uuid": _stable_uuid("bone:" + name),
        "name": name,
        "isOpen": True,
        "children": children,
    }


def _cube_document(name: str) -> dict[str, Any]:
    _bone, start, end, material_name = BOXES[name]
    material_index = next(i for i, item in enumerate(PALETTE) if item[0] == material_name)
    uv_x = (material_index % 4) * 16
    uv_y = (material_index // 4) * 16
    uv = [uv_x, uv_y, uv_x + 16, uv_y + 16]
    faces = {
        face: {"uv": list(uv), "texture": 0}
        for face in ("north", "east", "south", "west", "up", "down")
    }
    return {
        "name": name,
        "from": [float(x) for x in start],
        "to": [float(x) for x in end],
        "origin": [0.0, 0.0, 0.0],
        "uv_offset": [0, 0],
        "autouv": 0,
        "color": 0,
        "shade": True,
        "faces": faces,
        "type": "cube",
        "uuid": _stable_uuid("cube:" + name),
    }


def _tree_for_bone(name: str) -> dict[str, Any]:
    children: list[Any] = [
        _stable_uuid("cube:" + box_name)
        for box_name in BOXES_BY_BONE.get(name, [])
    ]
    children.extend(_tree_for_bone(child) for child, parent in PARENTS.items() if parent == name)
    return _outliner_node(name, children)


def _keyframe(sample_time: float, channel: str, values: list[float]) -> dict[str, Any]:
    return {
        "uuid": str(uuid.uuid4()),
        "time": round(sample_time, 4),
        "channel": channel,
        "interpolation": "linear",
        "data_points": [{"x": values[0], "y": values[1], "z": values[2]}],
    }


def build_blockbench_document(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("schema") != "firemotion.blockbench.motion.v1":
        raise ValueError("Unsupported Blender motion export schema")
    duration = payload.get("duration_seconds")
    if isinstance(duration, bool) or not isinstance(duration, (int, float)):
        raise ValueError("Animation duration must be numeric")
    duration = float(duration)
    if not math.isfinite(duration) or duration <= 0 or duration > MAX_ANIMATION_SECONDS:
        raise ValueError("Blockbench animation duration must be between 0 and 60 seconds")

    rest = payload.get("bone_rest")
    samples = payload.get("samples")
    if not isinstance(rest, dict) or not isinstance(samples, list):
        raise ValueError("Blender motion export is missing bone rest data or samples")
    if not 2 <= len(samples) <= MAX_SAMPLES:
        raise ValueError("Blockbench export sample count is outside its safe limit")

    origins: dict[str, list[float]] = {}
    for bone_name in BONES:
        bone_data = rest.get(bone_name)
        if not isinstance(bone_data, dict):
            raise ValueError(f"Missing rest data for bone: {bone_name}")
        origins[bone_name] = _bb_point(
            _finite_triplet(bone_data.get("head"), bone_name + " head")
        )

    normalized_samples: list[tuple[float, dict[str, dict[str, list[float]]]]] = []
    # Root motion is exported relative to the first pose. BVH importers can
    # retain a large armature-space origin; preserving that offset would send
    # the Blockbench character far outside its editor viewport. Keep legitimate
    # travel, but bound it to a generous 64-pixel radius per axis.
    root_origin: list[float] | None = None
    root_motion_limit = 64.0
    previous_time = -1.0
    for index, sample in enumerate(samples):
        if not isinstance(sample, dict):
            raise ValueError("Motion sample must be an object")
        sample_time = sample.get("time")
        if isinstance(sample_time, bool) or not isinstance(sample_time, (int, float)):
            raise ValueError("Motion sample time must be numeric")
        sample_time = float(sample_time)
        if not math.isfinite(sample_time) or sample_time < 0 or sample_time > duration + 0.02:
            raise ValueError("Motion sample time is outside the animation duration")
        if sample_time <= previous_time:
            raise ValueError("Motion sample times must be strictly increasing")
        previous_time = sample_time
        transforms = sample.get("bones")
        if not isinstance(transforms, dict):
            raise ValueError("Motion sample is missing its bone transforms")
        normalized: dict[str, dict[str, list[float]]] = {}
        for bone_name in BONES:
            transform = transforms.get(bone_name)
            if not isinstance(transform, dict):
                raise ValueError(f"Motion sample is missing bone: {bone_name}")
            rotation = _finite_triplet(
                transform.get("rotation_degrees"), bone_name + " rotation", limit=720.0
            )
            position = _finite_triplet(
                transform.get("position"),
                bone_name + " position",
                limit=1_000_000.0 if bone_name == "root" else 100.0,
            )
            if bone_name == "root":
                if root_origin is None:
                    root_origin = position
                position = [
                    round(
                        max(-root_motion_limit, min(root_motion_limit, value - origin)),
                        4,
                    )
                    for value, origin in zip(position, root_origin)
                ]
            normalized[bone_name] = {"rotation": rotation, "position": position}
        normalized_samples.append((sample_time, normalized))

    if normalized_samples[0][0] > 0.02:
        raise ValueError("Blockbench animation must include a starting pose")
    if duration - normalized_samples[-1][0] > 0.15:
        raise ValueError("Blockbench animation must include its ending pose")

    groups = []
    for bone_name in BONES:
        groups.append({
            "uuid": _stable_uuid("bone:" + bone_name),
            "name": bone_name,
            "origin": origins[bone_name],
            "rotation": [0, 0, 0],
        })

    elements = [_cube_document(name) for name in BOXES]
    animators: dict[str, Any] = {}
    for bone_name in BONES:
        bone_uuid = _stable_uuid("bone:" + bone_name)
        rotation_keyframes = []
        position_keyframes = []
        has_position = False
        for sample_time, transforms in normalized_samples:
            transform = transforms[bone_name]
            rx, ry, rz = transform["rotation"]
            # Rotation basis has already been axis-converted in Blender; order
            # remains XYZ and Blockbench stores Euler values in degrees.
            rotation_keyframes.append(
                _keyframe(sample_time, "rotation", [rx, ry, rz])
            )
            # Blender has already converted this local bone offset into
            # Blockbench axes and pixel units using the parent-relative rig delta.
            converted_position = [round(value, 4) for value in transform["position"]]
            if any(abs(value) > 0.0001 for value in converted_position):
                has_position = True
            position_keyframes.append(
                _keyframe(sample_time, "position", converted_position)
            )
        keyframes = rotation_keyframes
        if has_position:
            keyframes.extend(position_keyframes)
        keyframes.sort(key=lambda item: (item["time"], item["channel"]))
        animators[bone_uuid] = {
            "name": bone_name,
            "type": "bone",
            "keyframes": keyframes,
        }

    animation = {
        "uuid": str(uuid.uuid4()),
        "name": "FireMotion generated movement",
        "loop": "once",
        "override": False,
        "length": round(duration, 4),
        "snapping": 100,
        "animators": animators,
    }

    model = {
        "meta": {
            "format_version": FORMAT_VERSION,
            "model_format": MODEL_FORMAT,
            "box_uv": False,
        },
        "name": "FireMotion animated voxel character",
        "resolution": {"width": 64, "height": 32},
        "elements": elements,
        "groups": groups,
        "outliner": [
            {
                "uuid": _stable_uuid("bone:root"),
                "name": "root",
                "isOpen": True,
                "children": [
                    _tree_for_bone("spine"),
                    _tree_for_bone("upper_leg.L"),
                    _tree_for_bone("upper_leg.R"),
                ],
            }
        ],
        "textures": [_texture_document()],
        "animations": [animation],
    }
    _validate_document(model)
    return model


def _validate_document(model: dict[str, Any]) -> None:
    meta = model.get("meta", {})
    if meta.get("format_version") != FORMAT_VERSION or meta.get("model_format") != MODEL_FORMAT:
        raise ValueError("Generated Blockbench project has an unsupported format header")
    groups = model.get("groups")
    elements = model.get("elements")
    animations = model.get("animations")
    if not isinstance(groups, list) or len(groups) != len(BONES):
        raise ValueError("Generated Blockbench skeleton is incomplete")
    if not isinstance(elements, list) or len(elements) != len(BOXES):
        raise ValueError("Generated Blockbench character geometry is incomplete")
    if not isinstance(animations, list) or len(animations) != 1:
        raise ValueError("Generated Blockbench animation is missing")
    group_ids = {group["uuid"] for group in groups}
    if len(group_ids) != len(groups):
        raise ValueError("Generated Blockbench bone UUIDs are not unique")
    element_ids = {element["uuid"] for element in elements}
    if len(element_ids) != len(elements):
        raise ValueError("Generated Blockbench cube UUIDs are not unique")
    texture = model.get("textures", [{}])[0]
    source = texture.get("source", "")
    if not source.startswith("data:image/png;base64,"):
        raise ValueError("Generated Blockbench texture is missing")
    png = base64.b64decode(source.split(",", 1)[1], validate=True)
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Generated Blockbench texture is not a valid PNG")
    animator_map = animations[0].get("animators", {})
    if set(animator_map) != group_ids:
        raise ValueError("Blockbench animation tracks do not match the generated skeleton")
    for animator in animator_map.values():
        keyframes = animator.get("keyframes", [])
        rotation_times = [
            keyframe["time"] for keyframe in keyframes
            if keyframe.get("channel") == "rotation"
        ]
        if len(rotation_times) < 2 or rotation_times != sorted(rotation_times):
            raise ValueError("Blockbench rotation track is incomplete or unordered")


def write_blockbench_animation(motion_path: Path, output_path: Path) -> dict[str, Any]:
    motion_path = Path(motion_path)
    output_path = Path(output_path)
    try:
        payload = json.loads(motion_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("Blender did not produce a readable Blockbench motion file") from exc
    if not isinstance(payload, dict):
        raise ValueError("Blender motion export must contain a JSON object")
    document = build_blockbench_document(payload)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(document, ensure_ascii=False, separators=(",", ":"), allow_nan=False),
        encoding="utf-8",
    )
    size = output_path.stat().st_size
    if size <= 0 or size > 16 * 1024 * 1024:
        output_path.unlink(missing_ok=True)
        raise ValueError("Generated Blockbench project exceeded its size limit")
    return {
        "path": str(output_path),
        "size_bytes": size,
        "bone_count": len(BONES),
        "cube_count": len(BOXES),
        "animation_seconds": document["animations"][0]["length"],
        "keyframe_count": sum(
            len(animator["keyframes"])
            for animator in document["animations"][0]["animators"].values()
        ),
        "models_download_to_phone": False,
    }
