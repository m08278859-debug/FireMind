"""Free self-hosted FireMotion renderer.

No paid AI providers, API tokens, downloaded model weights, user-supplied media,
or executable user scripts are used. Plain-text screenplays are converted into
a bounded shot list; Blender then renders an original, constrained 3D scene on
the FireMind server. This remains procedural 3D, not generative video AI.
"""
from __future__ import annotations

import json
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
    return {
        "configured": bool(blender and ffprobe),
        "engine": "Blender Eevee procedural 3D renderer",
        "blender_available": bool(blender),
        "ffprobe_available": bool(ffprobe),
        "paid_providers": False,
        "external_inference": False,
        "formats": ["mp4", "project-zip"],
        "note": (
            "Self-hosted procedural 3D story renderer with an original rigged mascot, "
            "scripted shot cuts, scene dressing, camera framing and dialogue captions. Not a generative AI model."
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
        "character": "original_stylized_creator_mascot",
        "asset_policy": "built_in_primitives_only",
        "external_assets": False,
        "user_scripts": False,
        "plain_text_screenplay": True,
        "story_seed": storyboard["seed"],
        "shot_count": storyboard["shot_count"],
        "shots": storyboard["shots"],
        "unique_environments": storyboard["unique_environments"],
        "unique_actions": storyboard["unique_actions"],
        "audio": False,
    }


_BLENDER_SCRIPT = r'''import bpy, json, math, os, sys
from mathutils import Vector

args = sys.argv[sys.argv.index("--") + 1:]
config_path, output_path, blend_path = args[:3]
with open(config_path, "r", encoding="utf-8") as handle:
    cfg = json.load(handle)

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

navy = material("Midnight navy", (0.018, 0.035, 0.085), 0.25, 0.3)
floor_mat = material("Stage charcoal", (0.035, 0.055, 0.10), 0.35, 0.32)
cyan = material("Electric cyan", (0.025, 0.65, 0.9), 0.25, 0.25, 0.35)
violet = material("Neon violet", (0.34, 0.10, 0.85), 0.2, 0.25, 0.25)
white = material("Warm white", (0.88, 0.93, 1.0), 0.0, 0.28)
skin = material("Warm stylized skin", (0.78, 0.43, 0.27), 0.0, 0.52)
story_palette_index = int(cfg.get("story_seed", 0)) % 4
jacket_palette = (
    (0.035, 0.32, 0.52),
    (0.18, 0.12, 0.42),
    (0.12, 0.34, 0.22),
    (0.46, 0.16, 0.08),
)
hair_palette = (
    (0.035, 0.025, 0.035),
    (0.10, 0.045, 0.025),
    (0.055, 0.075, 0.12),
    (0.16, 0.12, 0.045),
)
accent_palette = (
    (1.0, 0.32, 0.08),
    (0.10, 0.82, 0.96),
    (0.65, 0.30, 1.0),
    (0.35, 0.95, 0.42),
)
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
    bpy.ops.mesh.primitive_uv_sphere_add(segments=segments, ring_count=rings, radius=1, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    smooth(obj)
    if bone:
        group = obj.vertex_groups.new(name=bone)
        group.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
        mod = obj.modifiers.new("Rig deformation", "ARMATURE")
        mod.object = rig
        obj.parent = rig
        obj.matrix_parent_inverse = rig.matrix_world.inverted()
    return obj

def cylinder(name, location, radius, depth, mat, bevel=0.05):
    bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=radius, depth=depth, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    smooth(obj)
    if bevel:
        modifier = obj.modifiers.new("Soft machined edges", "BEVEL")
        modifier.width = bevel
        modifier.segments = 3
        obj.modifiers.new("Weighted corner normals", "WEIGHTED_NORMAL")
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
for eye_x in (-0.14, 0.14):
    eye_obj = sphere("Eye", (eye_x, -0.318, 2.015), (0.045, 0.025, 0.064), eye, "head", 20, 12)
    eye_objects.append(eye_obj)
    sphere("Eye highlight", (eye_x - 0.012, -0.342, 2.04), (0.012, 0.009, 0.016), white, "head", 12, 8)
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

# Sets begin hidden; the timeline switches only the environment selected by a beat.
for prop_group in environment_objects.values():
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

# Soft three-point lighting and world fill.
area_light("Key • softbox", (0, -4.5, 5.2), 1100, (0.68, 0.84, 1.0), 4.0, (0, 0, 1.25))
area_light("Fill • cyan", (-4.2, -1.5, 2.8), 800, (0.05, 0.65, 1.0), 3.5, (0, 0, 1.2))
area_light("Rim • violet", (3.4, 1.3, 3.7), 1250, (0.40, 0.16, 1.0), 3.0, (0, 0, 1.3))
area_light("Front • warm", (1.5, -4.0, 2.1), 300, (1.0, 0.62, 0.38), 2.3, (0, 0, 1.5))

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
scene.render.fps = 24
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
    "wide": ((0.0, -8.8, 3.0), 42.0),
    "medium": ((0.0, -7.0, 2.55), 52.0),
    "close": ((0.0, -4.8, 2.12), 70.0),
    "tracking": ((-3.8, -6.4, 2.65), 48.0),
    "low": ((0.0, -7.5, 1.0), 52.0),
    "side": ((-5.3, -5.8, 2.55), 50.0),
    "overhead": ((0.0, -5.0, 6.4), 46.0),
}
for shot in shots:
    start_frame = max(1, int(round(float(shot["start_seconds"]) * FPS)) + 1)
    end_frame = min(scene.frame_end, max(start_frame, int(round(float(shot["end_seconds"]) * FPS))))
    camera_location, lens = camera_presets.get(shot.get("camera", "medium"), camera_presets["medium"])
    bpy.ops.object.camera_add(location=camera_location)
    shot_camera = bpy.context.object
    shot_camera.name = "Shot %02d camera %s" % (shot.get("index", 1), shot.get("camera", "medium"))
    shot_camera.data.lens = lens
    shot_camera.rotation_euler = (Vector(target.location) - shot_camera.location).to_track_quat("-Z", "Y").to_euler()
    track = shot_camera.constraints.new(type="TRACK_TO")
    track.target = target
    track.track_axis = "TRACK_NEGATIVE_Z"
    track.up_axis = "UP_Y"
    shot_camera.keyframe_insert(data_path="location", frame=start_frame)
    shot_camera.location = (
        camera_location[0] * 0.97,
        camera_location[1] + 0.28,
        camera_location[2] + 0.06,
    )
    shot_camera.keyframe_insert(data_path="location", frame=end_frame)
    marker = scene.timeline_markers.new("SHOT_%02d_%s" % (shot.get("index", 1), shot.get("camera", "medium")),
                                        frame=start_frame)
    marker.camera = shot_camera
    if shot is shots[0]:
        scene.camera = shot_camera

    environment = shot.get("environment", "studio")
    for env_name, props in environment_objects.items():
        for prop in props:
            prop.hide_render = env_name != environment
            prop.keyframe_insert(data_path="hide_render", frame=start_frame)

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
    pose_bone.rotation_mode = "XYZ"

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
    }.get(action, 3.0)
    phase = (segment_time / cycle_seconds) * math.tau
    bounce = 0.035 * math.sin(phase * 2.0)
    if action == "jump":
        bounce += 0.42 * max(0.0, math.sin(phase))
    root.location = (0, 0, bounce)
    spine.rotation_euler = (0.025 * math.sin(phase), 0, 0.035 * math.sin(phase))
    head.rotation_euler = (0.025 * math.sin(phase * 1.3), 0, 0.025 * math.sin(phase * 0.7))

    wave_envelope = max(0.0, min(1.0, segment_time / 0.25, (segment_duration - segment_time) / 0.25))
    walk = (0.52 if action == "run" else 0.28) * math.sin(phase * 2.0)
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
    elif action == "walk":
        arm_l.rotation_euler = (0.0, 0.18 * math.sin(phase * 2.0), 0.05)
        arm_r.rotation_euler = (0.0, -0.18 * math.sin(phase * 2.0), -0.05)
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
        arm_l.rotation_euler = (0.0, -0.48, 0.18)
        arm_r.rotation_euler = (0.0, -0.48, -0.18)
    elif action == "point":
        arm_r.rotation_euler = (0.0, -0.32, -0.18)
        fore_r.rotation_euler = (0.0, 0.0, 0.72 + 0.08 * math.sin(phase))
    elif action == "react":
        arm_l.rotation_euler = (0.0, -0.52, 0.42)
        arm_r.rotation_euler = (0.0, -0.52, -0.42)
        head.rotation_euler = (0.16 * math.sin(phase), 0, 0.10 * math.sin(phase * 1.2))
    elif action == "look":
        head.rotation_euler = (0.04 * math.sin(phase), 0, 0.50 * math.sin(phase))
    # Procedural facial performance: periodic blinks plus shot-specific expression.
    blink_period = FPS * 3
    blink_phase = frame % blink_period
    blink_envelope = max(0.0, 1.0 - abs(blink_phase - FPS * 1.5) / 2.0)
    expression = shot.get("expression", "neutral")
    for eye_obj in eye_objects:
        expression_scale = 1.22 if expression == "surprised" else (1.08 if expression == "happy" else 1.0)
        eye_obj.scale.z = expression_scale * max(0.10, 1.0 - 0.90 * blink_envelope)
        eye_obj.keyframe_insert(data_path="scale", frame=frame)
    if shot.get("caption") or action in ("present", "nod"):
        mouth.scale.z = (1.35 if expression == "surprised" else 1.0) * (
            0.25 + 1.05 * (0.5 + 0.5 * math.sin(phase * 5.0))
        )
    else:
        mouth.scale.z = (1.35 if expression == "surprised" else 0.30) + 0.05 * math.sin(phase * 2.0)
    mouth.keyframe_insert(data_path="scale", frame=frame)

    for pose_bone in (root, spine, head, arm_l, arm_r, fore_l, fore_r, leg_l, leg_r):
        pose_bone.keyframe_insert(data_path="location" if pose_bone.name == "root" else "rotation_euler", frame=frame)

# Every shot camera has its own restrained push-in; marker cameras perform the cuts.
# Smooth interpolation for camera and body channels.
for animation in bpy.data.actions:
    for fcurve in animation.fcurves:
        for point in fcurve.keyframe_points:
            point.interpolation = "CONSTANT" if fcurve.data_path == "hide_render" else "BEZIER"

scene.frame_set(1)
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


def _make_project_bundle(mp4_path: Path, blend_path: Path, plan: dict[str, Any], out_path: Path) -> None:
    storyboard = {
        "project": "FireMotion Creator Studio",
        "plan": plan,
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
            "Procedural 3D mascot animation, not neural text-to-video.",
            "Only fixed built-in assets, procedural actions and generated shot cameras are used.",
            "Dialogue is displayed as captions only; no speech synthesis or soundtrack is included.",
            "No uploaded images, real-person likenesses or executable user scripts are accepted.",
            "Open the included .blend file in Blender to edit the scene and timeline.",
        ],
    }
    readme = (
        "FIREMOTION CREATOR PROJECT\n"
        "1) animation.mp4 is the rendered preview.\n"
        "2) firemotion_scene.blend is the editable Blender project.\n"
        "3) storyboard.json describes the deterministic shot plan.\n"
        "This is a constrained procedural 3D creator scene, not an AI-generated film.\n"
    )
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.write(mp4_path, "animation.mp4")
        archive.write(blend_path, "firemotion_scene.blend")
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
            config_path.write_text(json.dumps(plan), encoding="utf-8")
            script_path.write_text(_BLENDER_SCRIPT, encoding="utf-8")
            command = [
                blender, "--background", "--factory-startup", "--python",
                str(script_path), "--", str(config_path), str(mp4_path), str(blend_path),
            ]
            rendered = _run(
                command,
                timeout=min(int(timeout_seconds), MAX_RENDER_WALL_SECONDS),
                capture_output=True,
            )
            diagnostics = ((rendered.stderr or "") + " | " + (rendered.stdout or ""))[-1800:]
            if rendered.returncode != 0:
                raise FireMotionRenderError("Blender could not render the scene: " + diagnostics)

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
                _make_project_bundle(mp4_path, blend_path, plan, bundle_path)
                with zipfile.ZipFile(bundle_path, "r") as archive:
                    names = set(archive.namelist())
                    if names != {"animation.mp4", "firemotion_scene.blend", "storyboard.json", "README.txt"}:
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
