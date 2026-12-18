"""Free self-hosted FireMotion renderer.

No paid AI providers, API tokens, downloaded model weights, user-supplied media,
or executable user scripts are used. Plain-text screenplays are converted into
a bounded shot list; Blender then renders an original, constrained 3D scene on
the FireMind server. This remains procedural 3D, not generative video AI.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import zipfile
from pathlib import Path
from typing import Any

from safety_pipeline import inspect_generation_prompt
from firemotion_story import build_storyboard, MAX_SCRIPT_CHARS
from sprongmotion import model_status as sprongmotion_model_status, prepare_motion_bvh
from blockbench_export import write_blockbench_animation

LOGGER = logging.getLogger(__name__)

MAX_PROMPT_CHARS = MAX_SCRIPT_CHARS
MAX_OUTPUT_BYTES = 4 * 1024 * 1024 * 1024
MAX_INLINE_OUTPUT_BYTES = 48 * 1024 * 1024
MAX_RENDER_WALL_SECONDS = 30 * 60 * 60
RENDER_SECONDS_MIN = 2.0
RENDER_SECONDS_MAX = 60 * 60
FPS = 24
WIDTH = 1280
HEIGHT = 720
_RENDER_LOCK = threading.Lock()

# Only fixed built-in scenes/actions can reach Blender.
_ACTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("open", re.compile(r"\b(open|opens|opening|unlock|unlocks)\b|открывает|открыл|открыть|распах", re.I)),
    ("collect", re.compile(r"\b(pick up|collect|collects|take|takes)\b|поднимает|подобрал|берёт|взял|забирает", re.I)),
    ("activate", re.compile(r"\b(activate|activates|press|presses|pull|pulls|switch on)\b|активирует|нажимает|нажал|включает|дёргает рычаг", re.I)),
    ("inspect", re.compile(r"\b(inspect|inspects|examines|study|studies)\b|изучает|рассматривает|осматривает|проверяет", re.I)),
    ("climb", re.compile(r"\b(climb|climbs|climbing)\b|лезет|взбирается|карабкается", re.I)),
    ("fall", re.compile(r"\b(fall|falls|falling|trip|stumble)\b|падает|упал|спотывается|оступается", re.I)),
    ("sneak", re.compile(r"\b(sneak|sneaks|sneaking|tiptoe)\b|крад[её]тся|подкрадывается", re.I)),
    ("hide", re.compile(r"\b(hide|hides|hiding|crouch|crouches)\b|прячется|скрывается|приседает", re.I)),
    ("sit", re.compile(r"\b(sit|sits|sitting)\b|садится|сел|сидит", re.I)),
    ("wave", re.compile(r"\b(wave|waves|waving|hello|greet|greeting)\b|привет|машет|помах|здорова", re.I)),
    ("walk", re.compile(r"\b(walk|walking|walks|step|steps|enter|entering)\b|ид[её]т|шагает|шага|заходит", re.I)),
    ("dance", re.compile(r"\b(dance|dancing|dances|groove)\b|танц|двигается\s+под\s+музык", re.I)),
    ("present", re.compile(r"\b(present|presents|presenting|introduce|introduces|explains|showcase)\b|представля|показывает|объясняет", re.I)),
    ("nod", re.compile(r"\b(nod|nodding|nods|talk|talking|speaks|speaking)\b|кивает|говорит|рассказывает", re.I)),
    ("clap", re.compile(r"\b(clap|claps|clapping|applaud|applauds|applause)\b|хлопает|хлопк", re.I)),
    ("turn", re.compile(r"\b(turn|turns|turning|rotate|rotates)\b|поворачива|разворачива", re.I)),
)
_SCENE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("gaming", re.compile(r"\b(gaming|game|gamer|stream|streamer|esports)\b|игр|геймер|стрим", re.I)),
    ("podcast", re.compile(r"\b(podcast|podcaster|microphone|interview)\b|подкаст|микрофон|интервью", re.I)),
    ("stage", re.compile(r"\b(stage|concert|spotlight|show)\b|концерт|софит|театр", re.I)),
    ("outdoor", re.compile(r"\b(outdoor|park|nature|forest|sunset)\b|улиц|парк|природ|лес|закат", re.I)),
)
_TITLE_BY_SCENE = {
    "gaming": "GAME ON",
    "podcast": "CREATOR TALK",
    "stage": "THE SHOW",
    "outdoor": "NEW ADVENTURE",
    "studio": "NEW VIDEO",
}
_ACTION_TITLES = {
    "wave": "HELLO!",
    "walk": "LET'S GO",
    "dance": "MOVE WITH IT",
    "present": "WELCOME",
    "nod": "YOUR CREATOR",
}


class FireMotionRenderUnavailable(RuntimeError):
    pass


class FireMotionRenderError(RuntimeError):
    pass


def _resolve_binary(env_name: str, candidates: tuple[str, ...]) -> str | None:
    configured = os.getenv(env_name, "").strip()
    if configured:
        path = shutil.which(configured) or (configured if Path(configured).is_file() else None)
        return path
    for candidate in candidates:
        path = shutil.which(candidate)
        if path:
            return path
    return None


def renderer_status() -> dict[str, Any]:
    blender = _resolve_binary("FIREMIND_BLENDER_BIN", ("blender",))
    ffprobe = _resolve_binary("FIREMIND_FFPROBE_BIN", ("ffprobe",))
    motion_model = sprongmotion_model_status()
    return {
        "configured": bool(blender and ffprobe),
        "engine": "Blender Eevee with optional SprongMotion CPU motion generation",
        "blender_available": bool(blender),
        "ffprobe_available": bool(ffprobe),
        "motion_model": motion_model,
        "paid_providers": False,
        "external_inference": False,
        "models_download_to_phone": False,
        "formats": ["mp4", "project-zip"],
        "note": (
            "Self-hosted Blender renders the scene. When its CPU runtime is installed, "
            "SprongMotion generates body-motion BVH on the server; otherwise FireMotion "
            "uses the built-in procedural motion fallback. Model weights stay on the server."
        ),
    }


def build_scene_plan(prompt: str, duration_seconds: float) -> dict[str, Any]:
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > MAX_PROMPT_CHARS:
        raise ValueError(f"Scenario must contain 1 to {MAX_PROMPT_CHARS} characters")
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError) as exc:
        raise ValueError("Duration must be a number") from exc
    if not RENDER_SECONDS_MIN <= duration <= RENDER_SECONDS_MAX:
        raise ValueError(f"Duration must be between {RENDER_SECONDS_MIN:g} and {RENDER_SECONDS_MAX:g} seconds")

    decision = inspect_generation_prompt(prompt, "animation")
    if decision.blocked:
        raise PermissionError(decision.reply)

    # The user supplies plain screenplay text only. It is parsed into data;
    # neither Python, Blender code, external assets nor uploaded media are accepted.
    normalized = " ".join(prompt.casefold().split())
    storyboard = build_storyboard(prompt, duration)
    detected_actions = sorted(
        (
            (match.start(), name)
            for name, pattern in _ACTION_PATTERNS
            for match in [pattern.search(normalized)]
            if match
        ),
        key=lambda item: item[0],
    )
    actions: list[str] = []
    for _, name in detected_actions:
        if name not in actions:
            actions.append(name)
        if len(actions) == 4:
            break
    if not actions:
        actions = storyboard["unique_actions"][:4] or ["present"]
    action = actions[0]
    scene = next((name for name, pattern in _SCENE_PATTERNS if pattern.search(normalized)), "studio")
    visual_style = (
        "voxel"
        if re.search(r"\b(minecraft|voxel|blocky|block-style)\b|майнкрафт|блочн|кубическ", normalized, re.I)
        else "smooth"
    )

    return {
        "schema": "firemotion.storyboard.v2",
        "duration": round(duration, 2),
        "fps": FPS,
        "resolution": [WIDTH, HEIGHT],
        "scene": scene,
        "action": action,
        "actions": actions,
        "title": _ACTION_TITLES.get(action, "THE ADVENTURE"),
        "subtitle": _TITLE_BY_SCENE.get(scene, "ORIGINAL STORY"),
        "character": "original_voxel_creator" if visual_style == "voxel" else "original_stylized_creator_mascot",
        "visual_style": visual_style,
        "asset_policy": "built_in_primitives_only",
        "external_assets": False,
        "user_scripts": False,
        "plain_text_screenplay": True,
        "story_seed": storyboard["seed"],
        "shot_count": storyboard["shot_count"],
        "shots": storyboard["shots"],
        "cast": storyboard["cast"],
        "unique_environments": storyboard["unique_environments"],
        "unique_actions": storyboard["unique_actions"],
        "unique_props": storyboard["unique_props"],
        "audio": False,
    }


_BLENDER_SCRIPT = r'''import bpy, json, math, os, sys
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
config_path, output_path, blend_path, blockbench_obj_path, blockbench_motion_path = args[:5]
with open(config_path, "r", encoding="utf-8") as handle:
    cfg = json.load(handle)

FPS = int(cfg.get("fps", 24))
VOXEL_STYLE = cfg.get("visual_style") == "voxel"

# Deterministic clean scene: only Blender primitives and built-in text are used.
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
for block in bpy.data.materials:
    bpy.data.materials.remove(block)

def material(name, color, metallic=0.0, roughness=0.38, emission=None):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1.0)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if emission:
        bsdf.inputs["Emission Color"].default_value = (*color, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission
    return mat


def add_micro_bump(mat, scale=18.0, strength=0.07, distance=0.025):
    """Add subtle procedural surface breakup without external image assets."""
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    shader = nodes.get("Principled BSDF")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = scale
    noise.inputs["Detail"].default_value = 2.2
    noise.inputs["Roughness"].default_value = 0.62
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = distance
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], shader.inputs["Normal"])

navy = material("Midnight navy", (0.018, 0.035, 0.085), 0.25, 0.3)
floor_mat = material("Stage charcoal", (0.035, 0.055, 0.10), 0.35, 0.32)
cyan = material("Electric cyan", (0.025, 0.65, 0.9), 0.25, 0.25, 0.35)
violet = material("Neon violet", (0.34, 0.10, 0.85), 0.2, 0.25, 0.25)
white = material("Warm white", (0.88, 0.93, 1.0), 0.0, 0.28)
skin = material("Warm stylized skin", (0.78, 0.43, 0.27), 0.0, 0.52)
jacket_palette = (
    (0.035, 0.32, 0.52), (0.18, 0.12, 0.42),
    (0.12, 0.34, 0.22), (0.46, 0.16, 0.08),
    (0.08, 0.28, 0.38), (0.34, 0.18, 0.25),
    (0.24, 0.26, 0.09), (0.12, 0.18, 0.48),
)
hair_palette = (
    (0.035, 0.025, 0.035), (0.10, 0.045, 0.025),
    (0.055, 0.075, 0.12), (0.16, 0.12, 0.045),
    (0.20, 0.20, 0.23), (0.035, 0.10, 0.10),
    (0.25, 0.07, 0.035), (0.10, 0.06, 0.18),
)
accent_palette = (
    (1.0, 0.32, 0.08), (0.10, 0.82, 0.96),
    (0.65, 0.30, 1.0), (0.35, 0.95, 0.42),
    (1.0, 0.72, 0.12), (0.95, 0.28, 0.42),
    (0.18, 0.92, 0.68), (0.78, 0.54, 1.0),
)
story_palette_index = int(cfg.get("story_seed", 0)) % len(jacket_palette)
shirt = material("Creator jacket", jacket_palette[story_palette_index], 0.12, 0.34)
shirt_dark = material("Jacket trim", (0.018, 0.09, 0.17), 0.1, 0.35)
pants = material("Dark trousers", (0.055, 0.075, 0.13), 0.0, 0.48)
shoe = material("Sneakers", (0.03, 0.045, 0.075), 0.12, 0.34)
hair = material("Hair", hair_palette[story_palette_index], 0.0, 0.62)
eye = material("Eyes", (0.012, 0.018, 0.025), 0.0, 0.23)
accent = material("Accent color", accent_palette[story_palette_index], 0.15, 0.3, 0.12)

def smooth(obj):
    if obj.type == "MESH":
        for polygon in obj.data.polygons:
            polygon.use_smooth = True

def sphere(name, location, scale, mat, bone=None, segments=32, rings=20):
    if VOXEL_STYLE:
        bpy.ops.mesh.primitive_cube_add(size=1, location=location)
        obj = bpy.context.object
        obj.scale = tuple(float(value) * 2.0 for value in scale)
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=rings, radius=1, location=location)
        obj = bpy.context.object
        obj.scale = scale
    obj.name = name
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    if not VOXEL_STYLE:
        smooth(obj)
    if bone:
        obj["firemotion_character_mesh"] = True
        group = obj.vertex_groups.new(name=bone)
        group.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
        mod = obj.modifiers.new("Rig deformation", "ARMATURE")
        mod.object = rig
        obj.parent = rig
        obj.matrix_parent_inverse = rig.matrix_world.inverted()
    return obj

def cylinder(name, location, radius, depth, mat, bevel=0.05):
    if VOXEL_STYLE:
        bpy.ops.mesh.primitive_cube_add(size=1, location=location)
        obj = bpy.context.object
        obj.scale = (radius * 2.0, radius * 2.0, depth)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    else:
        bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=radius, depth=depth, location=location)
        obj = bpy.context.object
        if bevel:
            modifier = obj.modifiers.new("Soft machined edges", "BEVEL")
            modifier.width = bevel
            modifier.segments = 3
            obj.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
        smooth(obj)
    obj.name = name
    obj.data.materials.append(mat)
    return obj

def area_light(name, location, energy, color, size, target):
    data = bpy.data.lights.new(name, "AREA")
    data.energy = energy
    data.color = color
    data.shape = "DISK"
    data.size = size
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()
    return obj

# Stage and seamless studio background.
bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, -0.12))
floor = bpy.context.object
floor.name = "Studio floor"
floor.data.materials.append(floor_mat)

bpy.ops.mesh.primitive_plane_add(size=16, location=(0, 2.1, 3.2))
backdrop = bpy.context.object
backdrop.name = "Studio backdrop"
backdrop.rotation_euler[0] = math.radians(90)
backdrop.data.materials.append(navy)

cylinder("Circular creator platform", (0, 0, 0.0), 1.55, 0.18, floor_mat, 0.08)
cylinder("Cyan platform rim", (0, 0, -0.015), 1.56, 0.035, cyan, 0.012)
cylinder("Violet stage inset", (0, 0, -0.055), 1.38, 0.025, violet, 0.01)

# Graphic rings and vertical light bars frame the subject.
for index, x in enumerate((-3.05, 3.05)):
    bpy.ops.mesh.primitive_torus_add(major_radius=0.66, minor_radius=0.025, major_segments=64, minor_segments=12,
                                    location=(x, 1.65, 2.35), rotation=(math.radians(90), 0, 0))
    ring = bpy.context.object
    ring.name = "Neon halo " + str(index)
    ring.data.materials.append(cyan if index == 0 else violet)
for index, x in enumerate((-4.3, 4.3)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=(x, 1.5, 1.75))
    bar = bpy.context.object
    bar.name = "Vertical studio light " + str(index)
    bar.scale = (0.07, 0.09, 2.15)
    bar.data.materials.append(violet if index == 0 else cyan)
    bevel = bar.modifiers.new("Rounded light", "BEVEL")
    bevel.width = 0.06
    bevel.segments = 5

# Rig: separate rigidly weighted stylized body pieces follow a real armature.
arm_data = bpy.data.armatures.new("Creator mascot rig")
rig = bpy.data.objects.new("Creator mascot • RIG", arm_data)
bpy.context.collection.objects.link(rig)
bpy.ops.object.select_all(action="DESELECT")
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
bones = {}
def bone(name, head, tail, parent=None):
    item = arm_data.edit_bones.new(name)
    item.head = head
    item.tail = tail
    if parent:
        item.parent = bones[parent]
    bones[name] = item

bone("root", (0, 0, 0.05), (0, 0, 0.32))
bone("spine", (0, 0, 0.72), (0, 0, 1.55), "root")
bone("head", (0, 0, 1.50), (0, 0, 2.18), "spine")
bone("upper_arm.L", (-0.30, 0, 1.45), (-0.62, 0, 1.05), "spine")
bone("lower_arm.L", (-0.62, 0, 1.05), (-0.69, 0, 0.70), "upper_arm.L")
bone("upper_arm.R", (0.30, 0, 1.45), (0.62, 0, 1.05), "spine")
bone("lower_arm.R", (0.62, 0, 1.05), (0.69, 0, 0.70), "upper_arm.R")
bone("upper_leg.L", (-0.16, 0, 0.85), (-0.18, 0, 0.48), "root")
bone("lower_leg.L", (-0.18, 0, 0.48), (-0.18, 0, 0.12), "upper_leg.L")
bone("upper_leg.R", (0.16, 0, 0.85), (0.18, 0, 0.48), "root")
bone("lower_leg.R", (0.18, 0, 0.48), (0.18, 0, 0.12), "upper_leg.R")
bpy.ops.object.mode_set(mode="OBJECT")
rig.show_in_front = True
rig.data.display_type = "STICK"

# Torso, neck, head, jacket panels and limbs.
sphere("Torso • jacket", (0, 0, 1.22), (0.43, 0.29, 0.57), shirt, "spine")
sphere("Jacket collar", (0, -0.01, 1.62), (0.24, 0.26, 0.16), shirt_dark, "spine")
sphere("Neck", (0, 0, 1.68), (0.15, 0.15, 0.20), skin, "head")
sphere("Head", (0, 0, 1.98), (0.39, 0.34, 0.43), skin, "head")
sphere("Hair cap", (0, 0.025, 2.25), (0.405, 0.35, 0.24), hair, "head")
sphere("Hair fringe", (0, -0.26, 2.15), (0.27, 0.12, 0.13), hair, "head")
eye_objects = []
brow_objects = []
for eye_x in (-0.14, 0.14):
    eye_obj = sphere("Eye", (eye_x, -0.318, 2.015), (0.045, 0.025, 0.064), eye, "head", 20, 12)
    eye_objects.append(eye_obj)
    sphere("Eye highlight", (eye_x - 0.012, -0.342, 2.04), (0.012, 0.009, 0.016), white, "head", 12, 8)
    brow = sphere("Eyebrow", (eye_x, -0.315, 2.115), (0.065, 0.022, 0.018), hair, "head", 20, 10)
    brow_objects.append(brow)
sphere("Nose", (0, -0.345, 1.97), (0.045, 0.035, 0.055), skin, "head", 20, 12)
mouth = sphere("Animated mouth", (0, -0.35, 1.855), (0.052, 0.022, 0.022), eye, "head", 24, 12)
# Fixed gentle smile built from a bevelled curve.
smile_curve = bpy.data.curves.new("Friendly smile", "CURVE")
smile_curve.dimensions = "3D"
smile_curve.bevel_depth = 0.012
smile_curve.bevel_resolution = 3
smile = smile_curve.splines.new("POLY")
smile.points.add(8)
for i, point in enumerate(smile.points):
    x = -0.105 + i * 0.02625
    z = 1.855 + 0.055 * (1.0 - (x / 0.105) ** 2)
    point.co = (x, -0.326, z, 1)
smile_obj = bpy.data.objects.new("Friendly smile", smile_curve)
bpy.context.collection.objects.link(smile_obj)
smile_obj.data.materials.append(eye)
smile_obj.parent = rig
smile_obj.parent_type = "BONE"
smile_obj.parent_bone = "head"

# Weighted arms and hands.
for side, sign in (("L", -1), ("R", 1)):
    sphere("Shoulder " + side, (sign * 0.34, 0, 1.43), (0.23, 0.25, 0.23), shirt, "spine")
    sphere("Upper sleeve " + side, (sign * 0.48, 0, 1.24), (0.19, 0.20, 0.31), shirt, "upper_arm." + side)
    sphere("Forearm " + side, (sign * 0.65, 0, 0.87), (0.135, 0.145, 0.29), skin, "lower_arm." + side)
    sphere("Hand " + side, (sign * 0.70, -0.01, 0.67), (0.13, 0.12, 0.15), skin, "lower_arm." + side)
    sphere("Upper trousers " + side, (sign * 0.17, 0, 0.70), (0.19, 0.22, 0.32), pants, "upper_leg." + side)
    sphere("Lower trousers " + side, (sign * 0.18, 0, 0.34), (0.145, 0.17, 0.30), pants, "lower_leg." + side)
    sphere("Sneaker " + side, (sign * 0.18, -0.09, 0.10), (0.19, 0.31, 0.105), shoe, "lower_leg." + side)
    sphere("Sneaker trim " + side, (sign * 0.18, -0.30, 0.105), (0.14, 0.045, 0.035), white, "lower_leg." + side)

# Original low-poly story environments built from Blender primitives.
# These are stage sets, not downloaded assets or imported user models.
wood = material("Story wood", (0.20, 0.085, 0.035), 0.0, 0.72)
leaf = material("Story foliage", (0.055, 0.30, 0.12), 0.0, 0.68)
building = material("Story sandstone", (0.33, 0.39, 0.52), 0.12, 0.55)
lab_metal = material("Story lab metal", (0.16, 0.34, 0.44), 0.55, 0.28)
rock = material("Story stone", (0.18, 0.20, 0.25), 0.08, 0.82)
planet_mat = material("Story planet", (0.10, 0.34, 0.56), 0.22, 0.45)
roof_mat = material("Story roof", (0.38, 0.10, 0.075), 0.05, 0.65)

for textured, scale, strength in (
    (skin, 28.0, 0.035), (shirt, 22.0, 0.055), (pants, 18.0, 0.045),
    (hair, 24.0, 0.04), (wood, 12.0, 0.10), (leaf, 16.0, 0.08),
    (building, 14.0, 0.07), (lab_metal, 24.0, 0.045), (rock, 10.0, 0.12),
    (planet_mat, 8.0, 0.055), (roof_mat, 14.0, 0.08),
):
    add_micro_bump(textured, scale=scale, strength=strength)

def story_box(name, location, scale, mat):
    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    bevel = obj.modifiers.new("Story set bevel", "BEVEL")
    bevel.width = 0.08
    bevel.segments = 2
    return obj

environment_objects = {
    "forest": [],
    "city": [],
    "lab": [],
    "village": [],
    "cave": [],
    "space": [],
    "stage": [],
    "studio": [],
}
for index, x in enumerate((-3.9, -2.7, 2.7, 3.9)):
    trunk = cylinder("Forest tree trunk " + str(index), (x, 1.55, 1.1), 0.18, 2.2, wood, 0.025)
    crown = sphere("Forest tree crown " + str(index), (x, 1.55, 2.25), (0.72, 0.62, 0.82), leaf)
    environment_objects["forest"].extend((trunk, crown))
for index, x in enumerate((-4.0, -2.7, 2.7, 4.0)):
    block = story_box("City building " + str(index), (x, 2.0, 1.6), (0.95, 0.8, 3.2 + (index % 2) * 1.2), building)
    environment_objects["city"].append(block)
for index, x in enumerate((-3.5, -2.3, 2.3, 3.5)):
    pillar = cylinder("Laboratory column " + str(index), (x, 1.8, 1.7), 0.16, 3.4, lab_metal, 0.025)
    environment_objects["lab"].append(pillar)
    ring = cylinder("Laboratory ring " + str(index), (x, 1.8, 1.7), 0.36, 0.055, cyan, 0.01)
    ring.rotation_euler[0] = math.radians(90)
    environment_objects["lab"].append(ring)
for index, x in enumerate((-3.2, 3.2)):
    house = story_box("Village house " + str(index), (x, 2.0, 0.95), (1.45, 1.1, 1.9), wood)
    bpy.ops.mesh.primitive_cone_add(vertices=4, radius1=1.05, radius2=0.0, depth=1.1, location=(x, 2.0, 2.35))
    roof = bpy.context.object
    roof.name = "Village roof " + str(index)
    roof.data.materials.append(roof_mat)
    environment_objects["village"].extend((house, roof))
for index, x in enumerate((-3.6, -2.4, 2.4, 3.6)):
    boulder = sphere("Cave boulder " + str(index), (x, 1.6, 0.85 + (index % 2) * 0.5),
                     (0.75, 0.8, 0.75 + (index % 2) * 0.3), rock)
    environment_objects["cave"].append(boulder)
bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, radius=1, location=(3.3, 2.0, 2.0))
planet = bpy.context.object
planet.name = "Space planet"
planet.scale = (1.1, 0.35, 1.1)
planet.data.materials.append(planet_mat)
environment_objects["space"].append(planet)
bpy.ops.mesh.primitive_torus_add(major_radius=1.45, minor_radius=0.035, major_segments=64, minor_segments=12,
                                location=(3.3, 2.0, 2.0), rotation=(math.radians(76), 0, 0))
planet_ring = bpy.context.object
planet_ring.name = "Space planet ring"
planet_ring.data.materials.append(cyan)
environment_objects["space"].append(planet_ring)

# Script-selected story props. Only these safe built-in assets can be staged.
story_prop_objects = {
    "portal": [], "door": [], "chest": [], "computer": [],
    "control": [], "book": [], "vehicle": [], "map": [],
}
portal_core_mat = material("Portal core", (0.035, 0.28, 0.72), 0.08, 0.18, 1.8)
portal_ring_mat = material("Portal rim", (0.08, 0.72, 1.0), 0.55, 0.2, 1.4)
bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=32, radius=1, location=(2.65, 1.45, 1.55))
portal_core = bpy.context.object
portal_core.name = "Story portal core"
portal_core.scale = (0.66, 0.10, 0.95)
portal_core.data.materials.append(portal_core_mat)
bpy.ops.mesh.primitive_torus_add(major_radius=0.88, minor_radius=0.07, major_segments=64, minor_segments=16,
                                location=(2.65, 1.30, 1.55), rotation=(math.radians(90), 0, 0))
portal_ring = bpy.context.object
portal_ring.name = "Story portal ring"
portal_ring.data.materials.append(portal_ring_mat)
story_prop_objects["portal"].extend((portal_core, portal_ring))

# Hinged door with a visible frame.
door_frame_left = story_box("Story door frame left", (2.05, 1.24, 1.25), (0.13, 0.22, 2.5), lab_metal)
door_frame_right = story_box("Story door frame right", (3.15, 1.24, 1.25), (0.13, 0.22, 2.5), lab_metal)
door_frame_top = story_box("Story door frame top", (2.60, 1.24, 2.45), (1.2, 0.22, 0.16), lab_metal)
bpy.ops.object.empty_add(type="PLAIN_AXES", location=(2.12, 1.12, 0.05))
door_pivot = bpy.context.object
door_pivot.name = "Story door hinge"
door_panel = story_box("Story door panel", (2.62, 1.12, 1.22), (0.94, 0.16, 2.30), wood)
door_world = door_panel.matrix_world.copy()
door_panel.parent = door_pivot
door_panel.matrix_world = door_world
story_prop_objects["door"].extend((door_frame_left, door_frame_right, door_frame_top, door_panel))

# Treasure chest and an independently animated lid hinge.
chest_base = story_box("Story chest base", (2.55, 0.95, 0.36), (1.0, 0.72, 0.62), wood)
bpy.ops.object.empty_add(type="PLAIN_AXES", location=(2.55, 1.30, 0.66))
chest_pivot = bpy.context.object
chest_pivot.name = "Story chest hinge"
chest_lid = story_box("Story chest lid", (2.55, 0.93, 0.71), (1.04, 0.78, 0.16), accent)
chest_world = chest_lid.matrix_world.copy()
chest_lid.parent = chest_pivot
chest_lid.matrix_world = chest_world
story_prop_objects["chest"].extend((chest_base, chest_lid))

# Computer, control panel, book, vehicle and map props.
desk = story_box("Story computer desk", (2.55, 1.18, 0.62), (1.65, 0.72, 0.18), wood)
monitor = story_box("Story monitor", (2.55, 1.35, 1.30), (1.10, 0.16, 0.78), lab_metal)
screen = story_box("Story monitor screen", (2.55, 1.245, 1.32), (0.91, 0.025, 0.58), portal_core_mat)
story_prop_objects["computer"].extend((desk, monitor, screen))
control_base = story_box("Story control console", (2.55, 1.10, 0.68), (1.25, 0.60, 0.35), lab_metal)
console_button = sphere("Story console button", (2.55, 0.76, 0.90), (0.13, 0.08, 0.10), accent)
lever = cylinder("Story control lever", (2.95, 0.85, 1.00), 0.045, 0.48, accent, 0.02)
lever.rotation_euler[1] = math.radians(22)
story_prop_objects["control"].extend((control_base, console_button, lever))
book_cover = story_box("Story journal", (2.55, 0.95, 0.44), (0.65, 0.48, 0.12), accent)
book_pages = story_box("Story journal pages", (2.55, 0.91, 0.51), (0.58, 0.43, 0.045), white)
story_prop_objects["book"].extend((book_cover, book_pages))
vehicle_body = story_box("Story vehicle body", (2.60, 1.35, 0.82), (1.55, 0.66, 0.72), lab_metal)
vehicle_nose = sphere("Story vehicle nose", (3.38, 1.35, 0.82), (0.38, 0.35, 0.36), accent)
vehicle_window = story_box("Story vehicle window", (2.72, 0.99, 1.04), (0.62, 0.035, 0.34), portal_core_mat)
story_prop_objects["vehicle"].extend((vehicle_body, vehicle_nose, vehicle_window))
map_board = story_box("Story map board", (2.55, 1.24, 1.22), (1.35, 0.10, 0.95), wood)
map_sheet = story_box("Story map paper", (2.55, 1.17, 1.22), (1.16, 0.025, 0.77), white)
story_prop_objects["map"].extend((map_board, map_sheet))

# Sets begin hidden; the timeline switches only the environment selected by a beat.
for prop_group in environment_objects.values():
    for prop in prop_group:
        prop.hide_render = True
        prop.keyframe_insert(data_path="hide_render", frame=0)
for prop_group in story_prop_objects.values():
    for prop in prop_group:
        prop.hide_render = True
        prop.keyframe_insert(data_path="hide_render", frame=0)

# Small jacket emblem and glowing chest stripe.
sphere("Jacket badge", (0.22, -0.285, 1.42), (0.09, 0.025, 0.09), accent, "spine", 20, 12)
sphere("Jacket seam", (0, -0.294, 1.12), (0.29, 0.015, 0.018), cyan, "spine", 24, 12)

# Fixed title cards use a small allowlist; validated screenplay dialogue is rendered only as subtitles.
def text_object(name, body, location, size, mat):
    curve = bpy.data.curves.new(name, "FONT")
    curve.body = body
    curve.size = size
    curve.align_x = "CENTER"
    curve.extrude = 0.002
    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    obj.rotation_euler = (math.radians(90), 0, 0)
    obj.data.materials.append(mat)
    return obj

text_object("Main title", cfg["title"], (0, 0.65, 3.18), 0.42, white)
text_object("Scene subtitle", cfg["subtitle"], (0, 0.64, 2.82), 0.16, cyan)

# Soft three-point lighting and world fill. Light colors and power are
# animated per screenplay environment to establish distinct scene moods.
key_light = area_light("Key • softbox", (0, -4.5, 5.2), 1100, (0.68, 0.84, 1.0), 4.0, (0, 0, 1.25))
fill_light = area_light("Fill • cyan", (-4.2, -1.5, 2.8), 800, (0.05, 0.65, 1.0), 3.5, (0, 0, 1.2))
rim_light = area_light("Rim • violet", (3.4, 1.3, 3.7), 1250, (0.40, 0.16, 1.0), 3.0, (0, 0, 1.3))
front_light = area_light("Front • warm", (1.5, -4.0, 2.1), 300, (1.0, 0.62, 0.38), 2.3, (0, 0, 1.5))
light_profiles = {
    "forest": ((0.72, 0.84, 1.0), (0.16, 0.38, 0.24), (0.25, 0.62, 0.36), (1.0, 0.68, 0.38), (1250, 520, 1050, 260)),
    "city": ((1.0, 0.76, 0.52), (0.16, 0.28, 0.54), (0.48, 0.26, 0.70), (1.0, 0.78, 0.56), (1100, 700, 950, 330)),
    "lab": ((0.58, 0.84, 1.0), (0.08, 0.48, 0.82), (0.40, 0.16, 0.92), (0.42, 0.82, 1.0), (1050, 880, 1300, 220)),
    "village": ((1.0, 0.78, 0.54), (0.30, 0.48, 0.28), (0.68, 0.34, 0.16), (1.0, 0.70, 0.42), (1300, 600, 900, 380)),
    "cave": ((0.50, 0.65, 0.90), (0.22, 0.12, 0.32), (0.10, 0.52, 0.80), (1.0, 0.48, 0.20), (720, 340, 1250, 420)),
    "space": ((0.42, 0.68, 1.0), (0.12, 0.22, 0.60), (0.36, 0.18, 1.0), (0.24, 0.72, 1.0), (1050, 640, 1500, 220)),
    "studio": ((0.68, 0.84, 1.0), (0.05, 0.65, 1.0), (0.40, 0.16, 1.0), (1.0, 0.62, 0.38), (1100, 800, 1250, 300)),
    "stage": ((1.0, 0.74, 0.48), (0.22, 0.20, 0.70), (0.70, 0.18, 0.94), (1.0, 0.72, 0.48), (1200, 680, 1450, 360)),
}
shot_lights = (key_light, fill_light, rim_light, front_light)

# Shared framing target. Every screenplay beat gets its own virtual camera.
bpy.ops.object.empty_add(type="PLAIN_AXES", location=(0, 0, 1.48))
target = bpy.context.object
target.name = "Screenplay camera focus"

# Scene setup: 24 fps, 720p, Eevee. Render time is bounded by the API worker.
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in {x.identifier for x in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items} else "BLENDER_EEVEE"
scene.render.resolution_x = 1280
scene.render.resolution_y = 720
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.frame_start = 1
scene.frame_end = int(round(cfg["duration"] * 24))
# Blender 5.0+ gates video encoders behind media_type="VIDEO".
# Older Blender releases do not expose media_type, but accept FFMPEG directly.
if hasattr(scene.render.image_settings, "media_type"):
    scene.render.image_settings.media_type = "VIDEO"
scene.render.image_settings.file_format = "FFMPEG"
scene.render.ffmpeg.format = "MPEG4"
scene.render.ffmpeg.codec = "H264"
scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
scene.render.ffmpeg.ffmpeg_preset = "GOOD"
scene.render.filepath = output_path
scene.render.use_file_extension = True
scene.render.image_settings.color_mode = "RGB"
scene.render.film_transparent = False
scene.render.resolution_percentage = 100
scene.render.threads_mode = "FIXED"
scene.render.threads = 4
scene.render.use_persistent_data = True

if hasattr(scene, "eevee"):
    try:
        scene.eevee.taa_render_samples = 24
    except Exception:
        pass
scene.world.color = (0.018, 0.025, 0.055)
try:
    scene.view_settings.view_transform = "AgX"
except Exception:
    pass

# Subtle compositor glow on neon elements. Blender 5.0 moved the
# compositor node tree to its own data-block; keep a compatibility path for 4.x.
if hasattr(scene, "compositing_node_group"):
    compositor_tree = bpy.data.node_groups.new("FireMotion Compositor", "CompositorNodeTree")
    scene.compositing_node_group = compositor_tree
    render_layers = compositor_tree.nodes.new(type="CompositorNodeRLayers")
    glare = compositor_tree.nodes.new(type="CompositorNodeGlare")
    # Blender 5.0 moved legacy glare settings to node sockets and removed
    # glare_type/quality RNA properties. Keep compatibility with Blender 4.x.
    if hasattr(glare, "glare_type"):
        glare.glare_type = "FOG_GLOW"
    if hasattr(glare, "quality"):
        glare.quality = "MEDIUM"
    group_output = compositor_tree.nodes.new(type="NodeGroupOutput")
    compositor_tree.interface.new_socket(
        name="Image", in_out="OUTPUT", socket_type="NodeSocketColor"
    )
    compositor_tree.links.new(render_layers.outputs["Image"], glare.inputs["Image"])
    compositor_tree.links.new(glare.outputs["Image"], group_output.inputs["Image"])
else:
    scene.use_nodes = True
    compositor_tree = scene.node_tree
    compositor_tree.nodes.clear()
    render_layers = compositor_tree.nodes.new("CompositorNodeRLayers")
    glare = compositor_tree.nodes.new("CompositorNodeGlare")
    if hasattr(glare, "glare_type"):
        glare.glare_type = "FOG_GLOW"
    if hasattr(glare, "quality"):
        glare.quality = "MEDIUM"
    composite = compositor_tree.nodes.new("CompositorNodeComposite")
    compositor_tree.links.new(render_layers.outputs["Image"], glare.inputs["Image"])
    compositor_tree.links.new(glare.outputs["Image"], composite.inputs["Image"])

# Cinematic shot list: marker-driven camera cuts, controlled dolly moves,
# scene dressing changes and authored dialogue captions.
duration = cfg["duration"]
shots = cfg.get("shots") or [{
    "index": 1, "start_seconds": 0.0, "end_seconds": duration,
    "duration_seconds": duration, "action": cfg.get("action", "present"),
    "environment": "studio", "camera": "medium", "expression": "neutral", "caption": ""
}]
camera_presets = {
    "wide": ((0.0, -9.4, 3.05), 40.0),
    "medium": ((0.0, -7.0, 2.55), 52.0),
    "close": ((0.0, -4.8, 2.12), 70.0),
    "tracking": ((-3.8, -6.4, 2.65), 48.0),
    "low": ((0.0, -7.5, 1.0), 52.0),
    "side": ((-5.3, -5.8, 2.55), 50.0),
    "overhead": ((0.0, -5.0, 6.4), 46.0),
    "over_shoulder": ((-2.7, -5.3, 2.35), 58.0),
    "crane": ((0.0, -9.0, 5.5), 38.0),
    "orbit": ((4.9, -6.6, 3.0), 46.0),
    "dutch": ((-3.2, -6.0, 2.55), 50.0),
}
for shot in shots:
    start_frame = max(1, int(round(float(shot["start_seconds"]) * FPS)) + 1)
    end_frame = min(scene.frame_end, max(start_frame, int(round(float(shot["end_seconds"]) * FPS))))
    camera_location, lens = camera_presets.get(shot.get("camera", "medium"), camera_presets["medium"])
    speaker_index = int(shot.get("speaker_index", 0))
    has_cast = len(cfg.get("cast") or []) >= 2
    needs_interaction_frame = bool(shot.get("props")) and shot.get("camera") not in {"wide", "crane", "overhead"}
    if needs_interaction_frame:
        # Props are staged near x=2.55; center between the active actor and item
        # so a close-up can show both the hand gesture and the object response.
        speaker_x = (-0.86 if speaker_index % 2 == 0 else 0.86) if has_cast else 0.0
        focus_x = (speaker_x + 2.55) * 0.5
        lens = min(lens, 50.0)
    elif has_cast and shot.get("camera") not in {"wide", "crane", "overhead"}:
        focus_x = -0.86 if speaker_index % 2 == 0 else 0.86
    else:
        focus_x = 0.0
    camera_location = (camera_location[0] + focus_x, camera_location[1], camera_location[2])
    bpy.ops.object.camera_add(location=camera_location)
    shot_camera = bpy.context.object
    shot_camera.name = "Shot %02d camera %s" % (shot.get("index", 1), shot.get("camera", "medium"))
    shot_camera.data.lens = lens
    shot_camera.rotation_euler = (Vector(target.location) - shot_camera.location).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.object.empty_add(type="PLAIN_AXES", location=(focus_x, 0.0, 1.48))
    shot_focus = bpy.context.object
    shot_focus.name = "Shot %02d focus" % shot.get("index", 1)
    track = shot_camera.constraints.new(type="TRACK_TO")
    track.target = shot_focus
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    shot_camera.data.dof.use_dof = True
    shot_camera.data.dof.focus_object = shot_focus
    shot_camera.data.dof.aperture_fstop = 8.0 if shot.get("props") else (5.6 if shot.get("camera") in {"close", "over_shoulder"} else 8.0)
    shot_camera.keyframe_insert(data_path="location", frame=start_frame)
    move = shot.get("camera_move", "push_in")
    shot_action = shot.get("action", "present")
    track_span = 0.29 if shot_action in {"walk", "run", "sneak", "climb"} else 0.0
    jump_focus_lift = 0.18 if shot_action == "jump" else 0.0
    shot_focus.location = (focus_x - track_span, 0.0, 1.48)
    shot_focus.keyframe_insert(data_path="location", frame=start_frame)
    if jump_focus_lift:
        middle_frame = max(start_frame, (start_frame + end_frame) // 2)
        shot_focus.location = (focus_x, 0.0, 1.48 + jump_focus_lift)
        shot_focus.keyframe_insert(data_path="location", frame=middle_frame)
    shot_focus.location = (focus_x + track_span, 0.0, 1.48)
    shot_focus.keyframe_insert(data_path="location", frame=end_frame)
    end_x = camera_location[0] * 0.97
    end_y = camera_location[1] + 0.28
    end_z = camera_location[2] + 0.06
    if move == "tracking":
        end_x += 0.46
    elif move == "crane_up":
        end_z += 0.58
    elif move == "orbit":
        end_x -= 0.34
    elif move == "reveal":
        end_x += 0.28 if int(cfg.get("story_seed", 0)) % 2 else -0.28
        end_z += 0.20
    shot_camera.location = (end_x, end_y, end_z)
    shot_camera.keyframe_insert(data_path="location", frame=end_frame)
    shot_camera.data.lens = lens
    shot_camera.data.keyframe_insert(data_path="lens", frame=start_frame)
    shot_camera.data.lens = lens + (6.0 if move == "push_in" else 0.0)
    shot_camera.data.keyframe_insert(data_path="lens", frame=end_frame)
    if shot.get("camera") == "dutch":
        shot_camera.rotation_euler[2] += math.radians(4.5)
    marker = scene.timeline_markers.new("SHOT_%02d_%s" % (shot.get("index", 1), shot.get("camera", "medium")),
                                        frame=start_frame)
    marker.camera = shot_camera
    if shot is shots[0]:
        scene.camera = shot_camera

    environment = shot.get("environment", "studio")
    profile = light_profiles.get(environment, light_profiles["studio"])
    colors, energies = profile[:4], profile[4]
    for light_obj, light_color, light_energy in zip(shot_lights, colors, energies):
        light_obj.data.color = light_color
        light_obj.data.energy = light_energy
        light_obj.data.keyframe_insert(data_path="color", frame=start_frame)
        light_obj.data.keyframe_insert(data_path="energy", frame=start_frame)
    for env_name, props in environment_objects.items():
        for prop in props:
            prop.hide_render = env_name != environment
            prop.keyframe_insert(data_path="hide_render", frame=start_frame)

    selected_props = set(shot.get("props", []))
    for prop_name, prop_group in story_prop_objects.items():
        for prop in prop_group:
            prop.hide_render = prop_name not in selected_props
            prop.keyframe_insert(data_path="hide_render", frame=start_frame)
    action_name = shot.get("action", "present")
    if "door" in selected_props:
        door_pivot.rotation_euler[2] = 0.0
        door_pivot.keyframe_insert(data_path="rotation_euler", frame=start_frame)
        door_pivot.rotation_euler[2] = -1.18 if action_name in {"open", "hide"} else 0.0
        door_pivot.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    if "chest" in selected_props:
        chest_pivot.rotation_euler[1] = 0.0
        chest_pivot.keyframe_insert(data_path="rotation_euler", frame=start_frame)
        chest_pivot.rotation_euler[1] = -0.92 if action_name in {"open", "collect"} else 0.0
        chest_pivot.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    if "portal" in selected_props:
        portal_ring.rotation_euler[1] = 0.0
        portal_ring.keyframe_insert(data_path="rotation_euler", frame=start_frame)
        portal_ring.rotation_euler[1] = math.tau
        portal_ring.keyframe_insert(data_path="rotation_euler", frame=end_frame)
    if "control" in selected_props:
        console_button.location.z = 0.90
        console_button.keyframe_insert(data_path="location", frame=start_frame)
        console_button.location.z = 0.78 if action_name == "activate" else 0.90
        console_button.keyframe_insert(data_path="location", frame=end_frame)

    caption = str(shot.get("caption", "")).strip()
    if caption:
        caption_obj = text_object("Dialogue subtitle %02d" % shot.get("index", 1),
                                  caption, (0.0, -0.62, 0.28), 0.15, white)
        caption_obj.data.align_y = "CENTER"
        caption_obj.hide_render = True
        caption_obj.keyframe_insert(data_path="hide_render", frame=max(0, start_frame - 1))
        caption_obj.hide_render = False
        caption_obj.keyframe_insert(data_path="hide_render", frame=start_frame)
        if end_frame < scene.frame_end:
            caption_obj.hide_render = True
            caption_obj.keyframe_insert(data_path="hide_render", frame=end_frame + 1)
        if caption_obj.animation_data and caption_obj.animation_data.action:
            for curve in caption_obj.animation_data.action.fcurves:
                for point in curve.keyframe_points:
                    point.interpolation = "CONSTANT"


# Optional AI motion: a trusted, server-generated BVH is retargeted to the
# FireMotion rig. If import or retargeting fails, the established procedural
# animation below remains the fallback.
sprongmotion_enabled = False
sprongmotion_cfg = cfg.get("sprongmotion")
if isinstance(sprongmotion_cfg, dict):
    try:
        import addon_utils
        addon_utils.enable("io_anim_bvh", default_set=False)
        previous_names = {obj.name for obj in bpy.context.scene.objects}
        bvh_operator = bpy.ops.import_anim.bvh
        operator_properties = {
            prop.identifier for prop in bvh_operator.get_rna_type().properties
        }
        import_options = {
            "filepath": sprongmotion_cfg["bvh_path"],
            "global_scale": 0.01,
            "frame_start": 1,
            "use_fps_scale": False,
            "update_scene_fps": False,
            "update_scene_duration": False,
            "rotate_mode": "QUATERNION",
            "axis_forward": "Z",
            "axis_up": "Y",
        }
        # The official Blender 5 BVH add-on exposes target=ARMATURE, but
        # some packaged/extension registrations expose a smaller property set.
        if "target" in operator_properties:
            import_options["target"] = "ARMATURE"
        import_result = bvh_operator(**{
            key: value for key, value in import_options.items()
            if key in operator_properties
        })
        if "FINISHED" not in import_result:
            raise RuntimeError("Blender BVH importer did not finish")
        imported_armatures = [
            obj for obj in bpy.context.scene.objects
            if obj.type == "ARMATURE" and obj.name not in previous_names and obj != rig
        ]
        if not imported_armatures:
            raise RuntimeError("The generated BVH did not contain an armature")
        source_rig = imported_armatures[-1]
        source_names = set(source_rig.pose.bones.keys())
        target_map = (
            ("pelvis", "root"),
            ("l_hip", "upper_leg.L"),
            ("l_knee", "lower_leg.L"),
            ("r_hip", "upper_leg.R"),
            ("r_knee", "lower_leg.R"),
            ("spine3", "spine"),
            ("head", "head"),
            ("l_shoulder", "upper_arm.L"),
            ("l_elbow", "lower_arm.L"),
            ("r_shoulder", "upper_arm.R"),
            ("r_elbow", "lower_arm.R"),
        )
        if any(source_name not in source_names for source_name, _ in target_map):
            raise RuntimeError("The BVH skeleton does not match the expected 22-joint model")
        source_starts = [int(value) for value in sprongmotion_cfg["block_start_frames"]]
        if len(source_starts) != len(shots) + 1:
            raise RuntimeError("The BVH block map does not match the screenplay")
        for _, target_name in target_map:
            rig.pose.bones[target_name].rotation_mode = "QUATERNION"

        retargeted_frames = 0
        for shot_index, shot in enumerate(shots):
            source_start = source_starts[shot_index] + 1
            source_end = source_starts[shot_index + 1]
            target_start = max(1, int(round(float(shot["start_seconds"]) * FPS)) + 1)
            target_end = min(
                scene.frame_end,
                max(target_start, int(round(float(shot["end_seconds"]) * FPS))),
            )
            if source_end < source_start or target_end < target_start:
                raise RuntimeError("A generated motion block has an invalid frame range")
            for target_frame in range(target_start, target_end + 1):
                fraction = (
                    0.0 if target_end == target_start else
                    (target_frame - target_start) / (target_end - target_start)
                )
                source_frame = int(round(source_start + fraction * (source_end - source_start)))
                scene.frame_set(source_frame)
                bpy.context.view_layer.update()
                source_matrices = {
                    source_name: source_rig.pose.bones[source_name].matrix.copy()
                    for source_name, _ in target_map
                }
                source_rest = {
                    source_name: source_rig.data.bones[source_name].matrix_local.copy()
                    for source_name, _ in target_map
                }
                scene.frame_set(target_frame)
                for source_name, target_name in target_map:
                    source_delta = source_matrices[source_name] @ source_rest[source_name].inverted()
                    if source_name == "pelvis":
                        source_delta.translation *= 0.45
                    target_bone = rig.pose.bones[target_name]
                    target_bone.matrix = source_delta @ target_bone.bone.matrix_local
                bpy.context.view_layer.update()
                for _, target_name in target_map:
                    target_bone = rig.pose.bones[target_name]
                    target_bone.keyframe_insert(
                        data_path="location", frame=target_frame, group="SprongMotion CPU"
                    )
                    target_bone.keyframe_insert(
                        data_path="rotation_quaternion", frame=target_frame,
                        group="SprongMotion CPU"
                    )
                retargeted_frames += 1

        if retargeted_frames < len(shots):
            raise RuntimeError("Too few motion frames were retargeted")
        bpy.data.objects.remove(source_rig, do_unlink=True)
        scene.frame_set(1)
        sprongmotion_enabled = True
        print("[FireMotion] SprongMotion motion successfully retargeted to the FireMotion rig")
    except Exception as exc:
        try:
            rig.animation_data_clear()
            for pose_bone in rig.pose.bones:
                pose_bone.rotation_mode = "XYZ"
        except Exception:
            pass
        sprongmotion_enabled = False
        print("[FireMotion] SprongMotion retarget fallback:", str(exc)[:240])

# Animation follows each screenplay beat, not one global repeated gesture.
root = rig.pose.bones["root"]
spine = rig.pose.bones["spine"]
head = rig.pose.bones["head"]
arm_l = rig.pose.bones["upper_arm.L"]
arm_r = rig.pose.bones["upper_arm.R"]
fore_l = rig.pose.bones["lower_arm.L"]
fore_r = rig.pose.bones["lower_arm.R"]
leg_l = rig.pose.bones["upper_leg.L"]
leg_r = rig.pose.bones["upper_leg.R"]
for pose_bone in (root, spine, head, arm_l, arm_r, fore_l, fore_r, leg_l, leg_r):
    pose_bone.rotation_mode = "QUATERNION" if sprongmotion_enabled else "XYZ"

duration = cfg["duration"]
shot_index = 0
for frame in sorted(set(range(1, scene.frame_end + 1, 3)) | {scene.frame_end}):
    time = (frame - 1) / scene.render.fps
    while shot_index + 1 < len(shots) and time >= float(shots[shot_index]["end_seconds"]):
        shot_index += 1
    shot = shots[shot_index]
    action = shot.get("action", "present")
    segment_time = max(0.0, time - float(shot["start_seconds"]))
    segment_duration = max(0.1, float(shot["duration_seconds"]))
    cycle_seconds = {
        "wave": 3.2, "walk": 1.4, "run": 0.9, "jump": 1.25,
        "dance": 2.4, "present": 3.0, "nod": 2.0, "turn": 4.0,
        "clap": 1.4, "point": 2.2, "react": 1.8, "look": 2.6,
        "open": 2.2, "collect": 1.3, "activate": 1.8, "inspect": 2.3,
        "climb": 1.1, "hide": 2.0, "sit": 3.2, "fall": 1.4, "sneak": 2.2,
    }.get(action, 3.0)
    phase = (segment_time / cycle_seconds) * math.tau
    if not sprongmotion_enabled:
        bounce = 0.035 * math.sin(phase * 2.0)
        jump_duration = max(0.7, min(segment_duration, 1.15))
        jump_progress = min(1.0, segment_time / jump_duration)
        if action == "jump":
            # One readable anticipation-to-landing arc; it does not loop into repeated hops.
            bounce += 0.62 * 4.0 * jump_progress * (1.0 - jump_progress)
        travel_progress = min(1.0, max(0.0, segment_time / max(0.1, segment_duration)))
        travel_x = (travel_progress - 0.5) * (0.58 if action in ("walk", "run") else 0.24 if action == "climb" else 0.22 if action == "sneak" else 0.0)
        crouch = -0.22 if action in ("hide", "sneak", "sit", "collect") else -0.28 if action == "fall" else 0.0
        root.location = (travel_x, 0, bounce + crouch)
        root.rotation_euler = (0.0, 0.0, 0.0)
        if action == "fall":
            fall_progress = min(1.0, segment_time / max(0.5, min(segment_duration, 1.0)))
            root.rotation_euler = (0.18 * fall_progress, 0.0, 0.62 * fall_progress)
        spine.rotation_euler = (0.025 * math.sin(phase), 0, 0.035 * math.sin(phase))
        head.rotation_euler = (0.025 * math.sin(phase * 1.3), 0, 0.025 * math.sin(phase * 0.7))

        wave_envelope = max(0.0, min(1.0, segment_time / 0.25, (segment_duration - segment_time) / 0.25))
        walk = (0.52 if action == "run" else 0.09 if action == "sneak" else 0.28) * math.sin(phase * 2.0)
        arm_l.rotation_euler = (0.04 * math.sin(phase), 0, 0.02)
        arm_r.rotation_euler = (0.04 * math.sin(phase), 0, 0.02)
        fore_l.rotation_euler = (0, 0, 0.0)
        fore_r.rotation_euler = (0, 0, 0.0)
        leg_l.rotation_euler = (walk if action in ("walk", "run", "dance") else 0.025 * math.sin(phase), 0, 0)
        leg_r.rotation_euler = (-walk if action in ("walk", "run", "dance") else -0.025 * math.sin(phase), 0, 0)

        if action == "wave":
            arm_r.rotation_euler = (0.0, -0.45 - 0.25 * math.sin(phase * 3.0) * wave_envelope, -0.18)
            fore_r.rotation_euler = (0.0, 0.0, 0.30 * math.sin(phase * 3.0) * wave_envelope)
        elif action == "present":
            arm_r.rotation_euler = (0.0, -0.18 - 0.12 * math.sin(phase), -0.25)
            fore_r.rotation_euler = (0.0, 0.0, 0.22 + 0.08 * math.sin(phase))
        elif action == "dance":
            arm_l.rotation_euler = (0.0, -0.25 - 0.28 * math.sin(phase * 2.0), 0.2)
            arm_r.rotation_euler = (0.0, -0.25 + 0.28 * math.sin(phase * 2.0), -0.2)
            fore_l.rotation_euler = (0.0, 0.1 * math.sin(phase * 2.0), 0.18)
            fore_r.rotation_euler = (0.0, -0.1 * math.sin(phase * 2.0), -0.18)
        elif action in ("walk", "run", "sneak"):
            arm_swing = 0.18 if action == "walk" else 0.34 if action == "run" else 0.08
            forearm_swing = 0.06 if action == "walk" else 0.14 if action == "run" else 0.025
            arm_l.rotation_euler = (0.0, arm_swing * math.sin(phase * 2.0), 0.05)
            arm_r.rotation_euler = (0.0, -arm_swing * math.sin(phase * 2.0), -0.05)
            fore_l.rotation_euler = (0.0, 0.0, forearm_swing * max(0.0, math.sin(phase * 2.0)))
            fore_r.rotation_euler = (0.0, 0.0, -forearm_swing * max(0.0, -math.sin(phase * 2.0)))
            if action == "sneak":
                spine.rotation_euler = (0.08, 0, 0.0)
        elif action == "nod":
            head.rotation_euler = (0.12 * math.sin(phase * 2.0), 0, 0)
        elif action == "turn":
            head.rotation_euler = (0.04 * math.sin(phase), 0, 0.55 * math.sin(phase))
            spine.rotation_euler = (0, 0, 0.22 * math.sin(phase))
        elif action == "clap":
            arm_l.rotation_euler = (0.0, -0.22, 0.12 * math.sin(phase))
            arm_r.rotation_euler = (0.0, -0.22, -0.12 * math.sin(phase))
            fore_l.rotation_euler = (0.0, 0, -0.35 - 0.18 * abs(math.sin(phase * 2)))
            fore_r.rotation_euler = (0.0, 0, 0.35 + 0.18 * abs(math.sin(phase * 2)))
        elif action == "jump":
            anticipation = max(0.0, 1.0 - min(1.0, segment_time / 0.22))
            arm_l.rotation_euler = (0.0, -0.48 - 0.10 * anticipation, 0.18)
            arm_r.rotation_euler = (0.0, -0.48 - 0.10 * anticipation, -0.18)
        elif action == "fall":
            arm_l.rotation_euler = (0.0, -0.58, 0.42)
            arm_r.rotation_euler = (0.0, -0.52, -0.44)
            fore_l.rotation_euler = (0.0, 0.0, 0.18)
            fore_r.rotation_euler = (0.0, 0.0, -0.18)
        elif action == "point":
            arm_r.rotation_euler = (0.0, -0.32, -0.18)
            fore_r.rotation_euler = (0.0, 0.0, 0.72 + 0.08 * math.sin(phase))
        elif action == "react":
            arm_l.rotation_euler = (0.0, -0.52, 0.42)
            arm_r.rotation_euler = (0.0, -0.52, -0.42)
            head.rotation_euler = (0.16 * math.sin(phase), 0, 0.10 * math.sin(phase * 1.2))
        elif action == "look":
            head.rotation_euler = (0.04 * math.sin(phase), 0, 0.50 * math.sin(phase))
        elif action == "open":
            spine.rotation_euler = (0.08, 0, 0.10 * math.sin(phase))
            arm_r.rotation_euler = (0.0, -0.45, -0.20)
            fore_r.rotation_euler = (0.0, 0.0, 0.62 + 0.08 * math.sin(phase))
        elif action in ("activate", "inspect"):
            head.rotation_euler = (0.08 * math.sin(phase), 0, -0.22)
            arm_r.rotation_euler = (0.0, -0.38, -0.18)
            fore_r.rotation_euler = (0.0, 0.0, 0.52 + 0.06 * math.sin(phase))
        elif action == "collect":
            spine.rotation_euler = (0.24, 0, 0)
            arm_r.rotation_euler = (0.0, -0.12, -0.42)
            fore_r.rotation_euler = (0.0, 0.0, 0.46)
        elif action == "climb":
            arm_l.rotation_euler = (0.0, -0.54 + 0.20 * math.sin(phase), 0.18)
            arm_r.rotation_euler = (0.0, -0.54 - 0.20 * math.sin(phase), -0.18)
            leg_l.rotation_euler = (0.30 * math.sin(phase * 2.0), 0, 0)
            leg_r.rotation_euler = (-0.30 * math.sin(phase * 2.0), 0, 0)
        elif action == "hide":
            spine.rotation_euler = (-0.18, 0, 0)
            head.rotation_euler = (0.04 * math.sin(phase), 0, 0.18 * math.sin(phase))
            arm_l.rotation_euler = (0.0, -0.36, 0.25)
            arm_r.rotation_euler = (0.0, -0.36, -0.25)
        elif action == "sit":
            leg_l.rotation_euler = (0.70, 0, 0)
            leg_r.rotation_euler = (0.70, 0, 0)
            spine.rotation_euler = (0.06, 0, 0)
    # Procedural facial performance: periodic blinks plus shot-specific expression.
    blink_period = FPS * 3
    blink_phase = frame % blink_period
    blink_envelope = max(0.0, 1.0 - abs(blink_phase - FPS * 1.5) / 2.0)
    expression = shot.get("expression", "neutral")
    for eye_obj in eye_objects:
        expression_scale = 1.22 if expression == "surprised" else (1.08 if expression == "happy" else 0.96 if expression in {"worried", "sad"} else 1.0)
        eye_obj.scale.z = expression_scale * max(0.10, 1.0 - 0.90 * blink_envelope)
        eye_obj.keyframe_insert(data_path="scale", frame=frame)
    for brow_obj in brow_objects:
        brow_obj.scale.z = (
            1.45 if expression == "surprised"
            else 1.18 if expression == "focused"
            else 0.78 if expression == "sad"
            else 1.22 if expression == "worried"
            else 1.0
        )
        brow_obj.rotation_euler.y = 0.12 if expression == "worried" else (-0.08 if expression == "sad" else 0.0)
        brow_obj.keyframe_insert(data_path="scale", frame=frame)
        brow_obj.keyframe_insert(data_path="rotation_euler", frame=frame)
    if shot.get("caption") or action in ("present", "nod"):
        mouth.scale.z = (1.35 if expression == "surprised" else 0.82 if expression in {"worried", "sad"} else 1.0) * (
            0.25 + 1.05 * (0.5 + 0.5 * math.sin(phase * 5.0))
        )
    else:
        mouth.scale.z = (1.35 if expression == "surprised" else 0.30) + 0.05 * math.sin(phase * 2.0)
    mouth.keyframe_insert(data_path="scale", frame=frame)

    if not sprongmotion_enabled:
        for pose_bone in (root, spine, head, arm_l, arm_r, fore_l, fore_r, leg_l, leg_r):
            pose_bone.keyframe_insert(data_path="location" if pose_bone.name == "root" else "rotation_euler", frame=frame)
            if pose_bone.name == "root":
                pose_bone.keyframe_insert(data_path="rotation_euler", frame=frame)

# Add a second original character for dialogue-driven two-person scenes.
# The clone reuses the vetted rig/action, but has its own mesh data, materials and placement.
cast = cfg.get("cast") or []
companion_rig = None
if len(cast) >= 2:
    rig.location.x = -0.86
    source_children = [obj for obj in bpy.context.scene.objects if obj.parent == rig]
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    for child in source_children:
        child.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.duplicate()
    duplicates = list(bpy.context.selected_objects)
    companion_rig = next((obj for obj in duplicates if obj.type == "ARMATURE"), None)
    if companion_rig is not None:
        companion_rig.name = "Companion • RIG"
        companion_rig.data = companion_rig.data.copy()
        companion_rig.location.x = 0.86
        companion_rig.rotation_euler[2] = math.radians(8.0)
        companion_jacket = material(
            "Companion jacket", jacket_palette[(story_palette_index + 3) % len(jacket_palette)], 0.12, 0.34
        )
        companion_hair = material(
            "Companion hair", hair_palette[(story_palette_index + 5) % len(hair_palette)], 0.0, 0.62
        )
        companion_accent = material(
            "Companion accent", accent_palette[(story_palette_index + 2) % len(accent_palette)], 0.15, 0.3, 0.12
        )
        for duplicate in duplicates:
            if duplicate == companion_rig:
                continue
            if duplicate.type == "MESH":
                duplicate.data = duplicate.data.copy()
                for slot_index, old_material in enumerate(duplicate.data.materials):
                    if old_material == shirt:
                        duplicate.data.materials[slot_index] = companion_jacket
                    elif old_material == hair:
                        duplicate.data.materials[slot_index] = companion_hair
                    elif old_material == accent:
                        duplicate.data.materials[slot_index] = companion_accent
                for modifier in duplicate.modifiers:
                    if modifier.type == "ARMATURE":
                        modifier.object = companion_rig
            if duplicate.parent == rig:
                world_matrix = duplicate.matrix_world.copy()
                duplicate.parent = companion_rig
                duplicate.matrix_world = world_matrix

# Dialogue framing follows the active speaker: speaker-focused close-ups and
# over-the-shoulder cuts keep the current speaker in focus.
# Every shot camera has its own restrained push-in; marker cameras perform the cuts.
# Smooth interpolation for camera and body channels.
# Blender 5.0 removed Action.fcurves; fetch curves from each slot's channelbag.
for animation in bpy.data.actions:
    fcurve_collections = []
    if hasattr(animation, "fcurves"):
        fcurve_collections.append(animation.fcurves)
    else:
        for layer in getattr(animation, "layers", []):
            for strip in layer.strips:
                for slot in getattr(animation, "slots", []):
                    try:
                        channelbag = strip.channelbag(slot)
                    except (AttributeError, TypeError, RuntimeError):
                        channelbag = None
                    if channelbag is not None:
                        fcurve_collections.append(channelbag.fcurves)
    for fcurves in fcurve_collections:
        for fcurve in fcurves:
            for point in fcurve.keyframe_points:
                point.interpolation = "CONSTANT" if fcurve.data_path == "hide_render" else "BEZIER"

if companion_rig is not None:
    # The second actor gets an independent performance instead of a duplicate of
    # the protagonist's exact animation. Dialogue turns drive the speaking role.
    companion_rig.animation_data_clear()
    companion_root = companion_rig.pose.bones["root"]
    companion_spine = companion_rig.pose.bones["spine"]
    companion_head = companion_rig.pose.bones["head"]
    companion_arm_l = companion_rig.pose.bones["upper_arm.L"]
    companion_arm_r = companion_rig.pose.bones["upper_arm.R"]
    companion_fore_l = companion_rig.pose.bones["lower_arm.L"]
    companion_fore_r = companion_rig.pose.bones["lower_arm.R"]
    companion_leg_l = companion_rig.pose.bones["upper_leg.L"]
    companion_leg_r = companion_rig.pose.bones["upper_leg.R"]
    companion_bones = (
        companion_root, companion_spine, companion_head,
        companion_arm_l, companion_arm_r, companion_fore_l, companion_fore_r,
        companion_leg_l, companion_leg_r,
    )
    for pose_bone in companion_bones:
        pose_bone.rotation_mode = "XYZ"
    companion_shot_index = 0
    for frame in sorted(set(range(1, scene.frame_end + 1, 3)) | {scene.frame_end}):
        time = (frame - 1) / FPS
        while (companion_shot_index + 1 < len(shots)
               and time >= float(shots[companion_shot_index]["end_seconds"])):
            companion_shot_index += 1
        shot = shots[companion_shot_index]
        speaker_index = int(shot.get("speaker_index", 0))
        has_dialogue = bool(shot.get("speaker"))
        companion_is_speaking = has_dialogue and speaker_index == 1
        primary_is_listening = has_dialogue and speaker_index == 1
        local_time = max(0.0, time - float(shot["start_seconds"]))
        beat_phase = local_time * math.tau / 2.4
        companion_root.location = (0.0, 0.0, 0.018 * math.sin(beat_phase * 1.7))
        companion_spine.rotation_euler = (0.012 * math.sin(beat_phase), 0.0, 0.025 * math.sin(beat_phase * 0.7))
        companion_head.rotation_euler = (0.025 * math.sin(beat_phase * 1.3), 0.0, 0.10 + 0.035 * math.sin(beat_phase))
        companion_arm_l.rotation_euler = (0.0, 0.025 * math.sin(beat_phase), 0.025)
        companion_arm_r.rotation_euler = (0.0, -0.025 * math.sin(beat_phase), -0.025)
        companion_fore_l.rotation_euler = (0.0, 0.0, 0.02 * math.sin(beat_phase))
        companion_fore_r.rotation_euler = (0.0, 0.0, -0.02 * math.sin(beat_phase))
        companion_leg_l.rotation_euler = (0.012 * math.sin(beat_phase), 0.0, 0.0)
        companion_leg_r.rotation_euler = (-0.012 * math.sin(beat_phase), 0.0, 0.0)
        if companion_is_speaking:
            # Subtle speech gestures: alternating hand emphasis and natural nods.
            companion_head.rotation_euler.x = 0.07 * math.sin(beat_phase * 2.0)
            companion_arm_r.rotation_euler = (0.0, -0.20 - 0.09 * math.sin(beat_phase * 1.5), -0.16)
            companion_fore_r.rotation_euler = (0.0, 0.0, 0.30 + 0.10 * math.sin(beat_phase * 1.5))
            companion_arm_l.rotation_euler = (0.0, -0.08, 0.08)
        else:
            # Listening performance: hold eye-line, small nods and relaxed hands.
            nod = 0.045 if math.sin(beat_phase * 0.65) > 0.82 else 0.0
            companion_head.rotation_euler.x = nod
            companion_arm_r.rotation_euler = (0.0, 0.015, -0.035)
            companion_fore_r.rotation_euler = (0.0, 0.0, -0.015)
        for pose_bone in companion_bones:
            pose_bone.keyframe_insert(
                data_path="location" if pose_bone.name == "root" else "rotation_euler",
                frame=frame,
            )
        if primary_is_listening and not sprongmotion_enabled:
            # The first actor listens while the second character owns the line.
            head.rotation_euler = (0.018 * math.sin(beat_phase), 0.0, -0.18)
            spine.rotation_euler = (0.0, 0.0, -0.035)
            arm_l.rotation_euler = (0.0, 0.025, 0.035)
            arm_r.rotation_euler = (0.0, -0.025, -0.035)
            fore_l.rotation_euler = (0.0, 0.0, 0.015)
            fore_r.rotation_euler = (0.0, 0.0, -0.015)
            for pose_bone in (head, spine, arm_l, arm_r, fore_l, fore_r):
                pose_bone.keyframe_insert(data_path="rotation_euler", frame=frame)


def write_blockbench_obj(obj_path):
    """Export the original character mesh as a static OBJ/MTL editable in Blockbench."""
    mtl_path = os.path.splitext(obj_path)[0] + ".mtl"
    depsgraph = bpy.context.evaluated_depsgraph_get()
    inverse_rig = rig.matrix_world.inverted()
    character_meshes = [
        obj for obj in bpy.context.scene.objects
        if obj.type == "MESH"
        and obj.get("firemotion_character_mesh", False)
        and obj.parent == rig
    ]
    if not character_meshes:
        raise RuntimeError("No character meshes were available for the Blockbench export")
    material_table = {}
    vertex_offset = 0
    face_count = 0
    with open(obj_path, "w", encoding="utf-8", newline="\n") as obj_file:
        obj_file.write("# FireMotion original character mesh; static Blockbench editing copy.\n")
        obj_file.write("mtllib " + os.path.basename(mtl_path) + "\n")
        for character_obj in character_meshes:
            evaluated = character_obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            if mesh is None:
                continue
            try:
                transform = inverse_rig @ evaluated.matrix_world
                safe_object_name = "".join(
                    char if char.isalnum() else "_" for char in character_obj.name
                )
                obj_file.write("o " + safe_object_name + "\n")
                for vertex in mesh.vertices:
                    point = transform @ vertex.co
                    obj_file.write("v %.6f %.6f %.6f\n" % (point.x, point.y, point.z))
                current_material = None
                for polygon in mesh.polygons:
                    material = (
                        mesh.materials[polygon.material_index]
                        if polygon.material_index < len(mesh.materials) else None
                    )
                    material_name = (
                        "".join(char if char.isalnum() else "_" for char in material.name)
                        if material else "FireMotion_Default"
                    )
                    if material_name not in material_table:
                        color = tuple(material.diffuse_color[:4]) if material else (0.65, 0.68, 0.72, 1.0)
                        material_table[material_name] = color
                    if material_name != current_material:
                        obj_file.write("usemtl " + material_name + "\n")
                        current_material = material_name
                    indices = [str(vertex_offset + index + 1) for index in polygon.vertices]
                    if len(indices) >= 3:
                        obj_file.write("f " + " ".join(indices) + "\n")
                        face_count += 1
                vertex_offset += len(mesh.vertices)
            finally:
                evaluated.to_mesh_clear()
    if vertex_offset < 1 or face_count < 1:
        raise RuntimeError("The Blockbench OBJ export contains no usable mesh faces")
    with open(mtl_path, "w", encoding="utf-8", newline="\n") as mtl_file:
        mtl_file.write("# FireMotion character material colors.\n")
        for material_name, color in material_table.items():
            mtl_file.write("newmtl " + material_name + "\n")
            mtl_file.write("Ka 0.040000 0.040000 0.040000\n")
            mtl_file.write("Kd %.6f %.6f %.6f\n" % (color[0], color[1], color[2]))
            mtl_file.write("Ks 0.100000 0.100000 0.100000\n")
            mtl_file.write("d %.6f\n\n" % color[3])

def write_blockbench_motion(path):
    """Sample the final evaluated rig into a bounded native-editor interchange file."""
    from mathutils import Matrix
    bone_names = (
        "root", "spine", "head",
        "upper_arm.L", "lower_arm.L",
        "upper_arm.R", "lower_arm.R",
        "upper_leg.L", "lower_leg.L",
        "upper_leg.R", "lower_leg.R",
    )
    missing = [name for name in bone_names if name not in rig.pose.bones]
    if missing:
        raise RuntimeError("The FireMotion rig is missing Blockbench bones: " + ", ".join(missing))
    duration_seconds = min(float(cfg.get("duration", 2.0)), 60.0)
    sample_rate = 12.0
    sample_count = min(721, max(2, int(math.ceil(duration_seconds * sample_rate)) + 1))
    conversion = Matrix((
        (1.0, 0.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, -1.0, 0.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    inverse_conversion = conversion.inverted()
    bone_parents = {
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
    blockbench_scale = 14.5
    bone_rest = {}
    for name in bone_names:
        rest_bone = rig.data.bones[name]
        bone_rest[name] = {
            "head": [float(value) for value in rest_bone.head_local],
            "tail": [float(value) for value in rest_bone.tail_local],
        }
    samples = []
    original_frame = scene.frame_current
    try:
        for index in range(sample_count):
            sample_time = duration_seconds * index / (sample_count - 1)
            frame_number = min(
                scene.frame_end,
                scene.frame_start + int(round(sample_time * FPS)),
            )
            scene.frame_set(frame_number)
            bpy.context.view_layer.update()
            world_deltas = {}
            for name in bone_names:
                rest_matrix = rig.data.bones[name].matrix_local.copy()
                pose_matrix = rig.pose.bones[name].matrix.copy()
                # Map the rest bone frame to its evaluated pose in armature space.
                # This includes parent motion, unlike matrix_basis alone.
                delta = pose_matrix @ rest_matrix.inverted()
                world_deltas[name] = conversion @ delta @ inverse_conversion
            transforms = {}
            for name in bone_names:
                parent_name = bone_parents[name]
                local_delta = (
                    world_deltas[name]
                    if parent_name is None
                    else world_deltas[parent_name].inverted() @ world_deltas[name]
                )
                local_rotation = local_delta.to_3x3()
                rotation_euler = local_rotation.to_euler("XYZ")
                rest_head = rig.data.bones[name].head_local
                parent_name = bone_parents[name]
                if parent_name is None:
                    local_rest_head = rest_head
                else:
                    local_rest_head = (
                        rest_head - rig.data.bones[parent_name].head_local
                    )
                pivot = (conversion.to_3x3() @ local_rest_head) * blockbench_scale
                translation = local_delta.to_translation() * blockbench_scale
                # The child pivot is parent-relative, not world-relative. This
                # preserves nested group transforms in Blockbench's hierarchy.
                position_offset = translation - pivot + local_rotation @ pivot
                transforms[name] = {
                    "rotation_degrees": [
                        math.degrees(rotation_euler.x),
                        math.degrees(rotation_euler.y),
                        math.degrees(rotation_euler.z),
                    ],
                    "position": [
                        float(position_offset.x),
                        float(position_offset.y),
                        float(position_offset.z),
                    ],
                }
            samples.append({
                "time": round(sample_time, 4),
                "bones": transforms,
            })
    finally:
        scene.frame_set(original_frame)
    payload = {
        "schema": "firemotion.blockbench.motion.v1",
        "source": "Blender evaluated FireMotion rig",
        "fps": sample_rate,
        "duration_seconds": round(duration_seconds, 4),
        "bone_rest": bone_rest,
        "samples": samples,
    }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, allow_nan=False)
    print("[FireMotion] Blockbench animation samples exported:", len(samples))


scene.frame_set(1)
try:
    write_blockbench_obj(blockbench_obj_path)
except Exception as exc:
    print("[FireMotion] Blockbench static mesh export unavailable:", str(exc)[:240])
if cfg.get("export_blockbench", False):
    write_blockbench_motion(blockbench_motion_path)
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
bpy.ops.render.render(animation=True)
'''

def _run(
    command: list[str],
    *,
    timeout: int,
    capture_output: bool = True,
) -> subprocess.CompletedProcess[str]:
    # Do not pass server API keys or other process secrets into Blender/ffprobe.
    safe_env = {
        "PATH": os.getenv("PATH", "/usr/bin:/bin"),
        "HOME": os.getenv("HOME", "/tmp"),
        "LANG": "C.UTF-8",
        "OMP_NUM_THREADS": "4",
        "LIBGL_ALWAYS_SOFTWARE": "1",
        "EGL_PLATFORM": "surfaceless",
    }
    try:
        return subprocess.run(
            command, check=False,
            stdout=subprocess.PIPE if capture_output else subprocess.DEVNULL,
            stderr=subprocess.PIPE if capture_output else subprocess.DEVNULL,
            text=True, timeout=timeout, env=safe_env,
        )
    except subprocess.TimeoutExpired as exc:
        raise FireMotionRenderError("The animation render exceeded its time limit") from exc
    except OSError as exc:
        raise FireMotionRenderUnavailable("The local Blender renderer could not be started") from exc


def _validate_mp4(path: Path, ffprobe: str, expected_duration: float) -> dict[str, Any]:
    if not path.is_file() or path.stat().st_size < 512 or path.stat().st_size > MAX_OUTPUT_BYTES:
        raise FireMotionRenderError("The rendered video is empty or exceeds the file-size limit")
    with path.open("rb") as handle:
        if handle.read(12)[4:8] != b"ftyp":
            raise FireMotionRenderError("The renderer did not produce an MP4 container")
    result = _run([
        ffprobe, "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height,r_frame_rate",
        "-show_entries", "format=duration,size", "-of", "json", str(path),
    ], timeout=20)
    if result.returncode != 0:
        raise FireMotionRenderError("The rendered video failed media-container validation")
    try:
        metadata = json.loads(result.stdout)
        streams = metadata["streams"]
        video = [item for item in streams if item.get("codec_type") == "video"]
        if len(video) != 1 or len(streams) != 1:
            raise ValueError("unexpected stream count")
        stream = video[0]
        if stream.get("codec_name") != "h264":
            raise ValueError("unexpected codec")
        if stream.get("width") != WIDTH or stream.get("height") != HEIGHT:
            raise ValueError("unexpected resolution")
        numerator, denominator = map(int, stream.get("r_frame_rate", "0/1").split("/"))
        if denominator == 0 or numerator / denominator != FPS:
            raise ValueError("unexpected frame rate")
        duration = float(metadata["format"]["duration"])
        if not (RENDER_SECONDS_MIN - 0.1 <= duration <= RENDER_SECONDS_MAX + 0.2):
            raise ValueError("unexpected duration")
        if abs(duration - expected_duration) > max(1.0, expected_duration * 0.002):
            raise ValueError("duration does not match the requested project length")
        return {"duration": duration, "width": WIDTH, "height": HEIGHT, "fps": FPS}
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
        raise FireMotionRenderError("The rendered video did not pass FireMotion media validation") from exc


def _validate_blockbench_obj(path: Path) -> None:
    material_path = path.with_suffix(".mtl")
    if (
        not path.is_file() or path.stat().st_size < 128
        or path.stat().st_size > 64 * 1024 * 1024
        or not material_path.is_file() or material_path.stat().st_size > 4 * 1024 * 1024
    ):
        raise FireMotionRenderError("The Blockbench character mesh export is missing or too large")
    vertex_seen = False
    face_seen = False
    with path.open("r", encoding="utf-8", errors="strict") as handle:
        for line in handle:
            if line.startswith("v "):
                vertex_seen = True
            elif line.startswith("f "):
                face_seen = True
            if vertex_seen and face_seen:
                break
    if not vertex_seen or not face_seen:
        raise FireMotionRenderError("The Blockbench OBJ export has no valid vertices or faces")


def _make_project_bundle(
    mp4_path: Path,
    blend_path: Path,
    blockbench_obj_path: Path,
    blockbench_bbmodel_path: Path,
    plan: dict[str, Any],
    out_path: Path,
) -> None:
    storyboard = {
        "project": "FireMotion Creator Studio",
        "plan": plan,
        "motion_engine": plan.get("motion_engine", "Blender procedural fallback"),
        "blockbench_asset": "Native animated Blockbench .bbmodel with editable voxel rig and sampled keyframes; OBJ/MTL remains a static mesh copy. Full quality scene stays in Blender.",
        "shots": [
            {
                "index": shot["index"],
                "time": [shot["start_seconds"], shot["end_seconds"]],
                "action": shot["action"],
                "environment": shot["environment"],
                "camera": shot["camera"],
                "expression": shot["expression"],
                "caption": shot["caption"],
            }
            for shot in plan.get("shots", [])
        ],
        "limitations": [
            "SprongMotion provides CPU-generated human body motion when the optional server model is available; otherwise procedural motion is used.",
            "Blender retargets motion onto the original FireMotion rig and renders the scene.",
            "The native Blockbench .bbmodel contains a simplified voxel character, editable bone hierarchy and sampled keyframes for up to 60 seconds.",
            "The Blockbench .bbmodel is an edit-friendly voxel rig, not a byte-for-byte copy of the detailed Blender mesh; use the .blend file for full scene and mesh fidelity.",
            "The OBJ/MTL file remains a static mesh copy. The full cinematic scene, cameras, lights, props and complete timeline remain in Blender.",
            "SprongMotion has no finger joints and does not generate precise object contact; prop interaction remains constrained and scripted.",
            "Dialogue is displayed as captions only; no speech synthesis or soundtrack is included.",
            "No uploaded images, real-person likenesses or executable user scripts are accepted.",
            "Open firemotion_scene.blend in Blender for the complete editable scene. Open firemotion_blockbench_animation.bbmodel in Blockbench for the rig and animation timeline.",
        ],
    }
    readme = (
        "FIREMOTION CREATOR PROJECT\n"
        "1) animation.mp4 is the rendered preview.\n"
        "2) firemotion_scene.blend is the editable Blender project with the full rig and animation.\n"
        "3) firemotion_blockbench_animation.bbmodel is an editable Blockbench voxel rig with generated keyframes (up to 60 seconds).\n"
        "4) firemotion_blockbench_model.obj and firemotion_blockbench_model.mtl are a static mesh copy.\n"
        "5) storyboard.json describes the story beats and motion engine used.\n"
        "SprongMotion motion generation, when available, runs on the FireMind server CPU; model weights are not part of the Android APK.\n"
    )
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.write(mp4_path, "animation.mp4")
        archive.write(blend_path, "firemotion_scene.blend")
        archive.write(blockbench_obj_path, "firemotion_blockbench_model.obj")
        archive.write(blockbench_obj_path.with_suffix(".mtl"), "firemotion_blockbench_model.mtl")
        archive.write(blockbench_bbmodel_path, "firemotion_blockbench_animation.bbmodel")
        archive.writestr("storyboard.json", json.dumps(storyboard, ensure_ascii=False, indent=2))
        archive.writestr("README.txt", readme)


def render_firemotion_to_path(
    prompt: str,
    *,
    duration_seconds: float,
    output_format: str = "mp4",
    destination: Path,
    timeout_seconds: int = MAX_RENDER_WALL_SECONDS,
) -> dict[str, Any]:
    """Render a long-form project to server storage without reading it into RAM."""
    plan = build_scene_plan(prompt, duration_seconds)
    if output_format not in {"mp4", "project-zip"}:
        raise ValueError("FireMotion supports MP4 video or an editable project ZIP")
    if not 1 <= int(timeout_seconds) <= MAX_RENDER_WALL_SECONDS:
        raise ValueError("Render deadline must be between 1 second and 30 hours")

    status = renderer_status()
    if not status["configured"]:
        raise FireMotionRenderUnavailable(
            "Free self-hosted rendering requires Blender and ffprobe on the FireMind server"
        )
    blender = _resolve_binary("FIREMIND_BLENDER_BIN", ("blender",))
    ffprobe = _resolve_binary("FIREMIND_FFPROBE_BIN", ("ffprobe",))
    if not blender or not ffprobe:
        raise FireMotionRenderUnavailable("Blender or ffprobe is not installed on the FireMind server")

    destination = Path(destination).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise FireMotionRenderError("The target file already exists")
    if not _RENDER_LOCK.acquire(blocking=False):
        raise FireMotionRenderUnavailable("FireMotion is already rendering another job; try again shortly")
    try:
        free_bytes = shutil.disk_usage(destination.parent).free
        reserve_bytes = 512 * 1024 * 1024
        # Reserve by requested duration instead of demanding the one-hour maximum
        # for every short clip. The actual output is still capped and validated.
        estimated_mp4_bytes = min(
            MAX_OUTPUT_BYTES,
            int(plan["duration"] * 1_200_000),
        )
        required_bytes = reserve_bytes + estimated_mp4_bytes * (
            1 if output_format == "mp4" else 2
        )
        if free_bytes < required_bytes:
            raise FireMotionRenderUnavailable("Not enough free server disk space for this FireMotion project")
        with tempfile.TemporaryDirectory(prefix="firemotion-", dir=str(destination.parent)) as directory:
            work = Path(directory)
            config_path = work / "scene-plan.json"
            script_path = work / "firemotion_scene.py"
            mp4_path = work / "animation.mp4"
            blend_path = work / "firemotion_scene.blend"
            blockbench_obj_path = work / "firemotion_blockbench_model.obj"
            blockbench_motion_path = work / "firemotion_blockbench_motion.json"
            blockbench_bbmodel_path = work / "firemotion_blockbench_animation.bbmodel"
            # Model runtime and weights are server-only. If unavailable, the
            # renderer keeps the current procedural movement without failing.
            motion_data = prepare_motion_bvh(plan, work)
            bundle_plan = dict(plan)
            bundle_plan["motion_engine"] = (
                "SprongMotion-14M CPU + Blender" if motion_data
                else "Blender procedural fallback"
            )
            blender_config = dict(bundle_plan)
            blender_config["sprongmotion"] = motion_data
            blender_config["export_blockbench"] = output_format == "project-zip"
            config_path.write_text(json.dumps(blender_config), encoding="utf-8")
            script_path.write_text(_BLENDER_SCRIPT, encoding="utf-8")
            command = [
                blender, "--background", "--factory-startup", "--python",
                str(script_path), "--", str(config_path), str(mp4_path), str(blend_path),
                str(blockbench_obj_path), str(blockbench_motion_path),
            ]
            rendered = _run(
                command,
                timeout=min(int(timeout_seconds), MAX_RENDER_WALL_SECONDS),
                capture_output=True,
            )
            diagnostics = ((rendered.stderr or "") + " | " + (rendered.stdout or ""))[-1800:]
            if rendered.returncode != 0:
                raise FireMotionRenderError("Blender could not render the scene: " + diagnostics)

            # A BVH file being generated is not enough: only report the AI model
            # as used when Blender confirms that its skeleton was retargeted to
            # the FireMotion rig. A failed import keeps the procedural fallback.
            retarget_marker = "[FireMotion] SprongMotion motion successfully retargeted to the FireMotion rig"
            motion_model_used = bool(motion_data and retarget_marker in (rendered.stdout or ""))
            if motion_data and not motion_model_used:
                bundle_plan["motion_engine"] = "Blender procedural fallback"
                LOGGER.warning("SprongMotion BVH was generated but Blender did not confirm retargeting: %s", diagnostics)

            # Blender versions differ in whether FFmpeg appends a frame-range suffix
            # to the requested filepath. Accept exactly one matching generated MP4
            # and normalize it to the filename used by validation and ZIP packaging.
            if not mp4_path.is_file():
                generated_mp4s = sorted(
                    candidate for candidate in work.glob("animation*.mp4")
                    if candidate.is_file()
                )
                if len(generated_mp4s) == 1:
                    os.replace(generated_mp4s[0], mp4_path)
                else:
                    found = ", ".join(candidate.name for candidate in generated_mp4s) or "none"
                    raise FireMotionRenderError(
                        "Blender finished without one unambiguous MP4 output "
                        f"(found: {found}). {diagnostics}"
                    )
            if mp4_path.stat().st_size < 512:
                raise FireMotionRenderError(
                    f"Blender produced an MP4 smaller than the minimum valid size "
                    f"({mp4_path.stat().st_size} bytes). {diagnostics}"
                )
            media_info = _validate_mp4(mp4_path, ffprobe, plan["duration"])

            if output_format == "mp4":
                final_source = mp4_path
                mime_type = "video/mp4"
                file_name = "FireMotion-Creator-Animation.mp4"
            else:
                bundle_path = work / "FireMotion-Creator-Project.zip"
                if not blend_path.is_file() or blend_path.stat().st_size > MAX_OUTPUT_BYTES:
                    raise FireMotionRenderError("The editable Blender project is missing or too large")
                _validate_blockbench_obj(blockbench_obj_path)
                if not blockbench_motion_path.is_file():
                    raise FireMotionRenderError("Blender did not export the Blockbench animation samples")
                try:
                    blockbench_info = write_blockbench_animation(
                        blockbench_motion_path, blockbench_bbmodel_path
                    )
                except (OSError, ValueError) as exc:
                    raise FireMotionRenderError(
                        "The native animated Blockbench project could not be created: " + str(exc)
                    ) from exc
                _make_project_bundle(
                    mp4_path, blend_path, blockbench_obj_path,
                    blockbench_bbmodel_path, bundle_plan, bundle_path
                )
                with zipfile.ZipFile(bundle_path, "r") as archive:
                    names = set(archive.namelist())
                    if names != {
                        "animation.mp4", "firemotion_scene.blend",
                        "firemotion_blockbench_model.obj", "firemotion_blockbench_model.mtl",
                        "firemotion_blockbench_animation.bbmodel",
                        "storyboard.json", "README.txt",
                    }:
                        raise FireMotionRenderError("The editable project package failed archive validation")
                if bundle_path.stat().st_size > MAX_OUTPUT_BYTES:
                    raise FireMotionRenderError("The editable project bundle exceeds the file-size limit")
                final_source = bundle_path
                mime_type = "application/zip"
                file_name = "FireMotion-Creator-Project.zip"

            if final_source.stat().st_size <= 0 or final_source.stat().st_size > MAX_OUTPUT_BYTES:
                raise FireMotionRenderError("The completed project exceeds the server storage limit")
            # Atomic same-volume rename prevents downloads of partial media and avoids
            # loading or duplicating a multi-gigabyte file in the gateway process.
            os.replace(final_source, destination)
            return {
                "path": str(destination),
                "size_bytes": destination.stat().st_size,
                "mime_type": mime_type,
                "file_name": file_name,
                "format": output_format,
                "model": "firemotion-local-blender",
                "motion_engine": bundle_plan["motion_engine"],
                "motion_model": "SprongMotion-14M" if motion_model_used else None,
                "blockbench_export": (
                    "animated-native-bbmodel" if output_format == "project-zip" else None
                ),
                "blockbench_animation_seconds": (
                    blockbench_info["animation_seconds"] if output_format == "project-zip" else None
                ),
                "models_download_to_phone": False,
                "media_validation": media_info,
            }
    finally:
        _RENDER_LOCK.release()


def render_firemotion(
    prompt: str,
    *,
    duration_seconds: float,
    output_format: str = "mp4",
) -> dict[str, Any]:
    """Compatibility helper for short tests; production jobs use the file API."""
    with tempfile.TemporaryDirectory(prefix="firemotion-inline-") as directory:
        extension = ".mp4" if output_format == "mp4" else ".zip"
        target = Path(directory) / ("result" + extension)
        result = render_firemotion_to_path(
            prompt,
            duration_seconds=duration_seconds,
            output_format=output_format,
            destination=target,
            timeout_seconds=MAX_RENDER_WALL_SECONDS,
        )
        if result["size_bytes"] > MAX_INLINE_OUTPUT_BYTES:
            raise FireMotionRenderError("Use the FireMotion job download for large results")
        return {
            **result,
            "bytes": target.read_bytes(),
        }
