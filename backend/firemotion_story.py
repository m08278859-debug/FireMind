"""Deterministic screenplay-to-shot planning for FireMotion.

The input is plain screenplay text, never executable code. This module turns
scene headings, action descriptions and dialogue into a bounded shot list.
Blender receives only this validated JSON plan and runs a fixed scene script.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

MAX_SCRIPT_CHARS = 8_000
MAX_SHOTS = 24

_ACTIONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("run", re.compile(r"\b(run|runs|running|sprint|sprints)\b|бежит|побежал|мчится", re.I)),
    ("jump", re.compile(r"\b(jump|jumps|jumping|leap|leaps)\b|прыгает|подпрыг|перепрыг", re.I)),
    ("walk", re.compile(r"\b(walk|walks|walking|enter|enters|leaves)\b|ид[её]т|шагает|заходит|входит|вош[её]л|вошла|уходит", re.I)),
    ("wave", re.compile(r"\b(wave|waves|waving|hello|greet|greeting)\b|привет|машет|помах|здорова", re.I)),
    ("point", re.compile(r"\b(point|points|pointing|show|shows)\b|указывает|показывает|указал", re.I)),
    ("dance", re.compile(r"\b(dance|dancing|groove)\b|танц|двигается\s+под\s+музык", re.I)),
    ("clap", re.compile(r"\b(clap|claps|clapping|applaud)\b|хлопает|хлопк", re.I)),
    ("react", re.compile(r"\b(react|reacts|surprised|shock|shocked)\b|удивил|удивл|испугал|вскрик", re.I)),
    ("turn", re.compile(r"\b(turn|turns|turning|rotate|rotates)\b|поворачива|разворачива", re.I)),
    ("look", re.compile(r"\b(look|looks|looking|watch|watches)\b|смотрит|оглядыва|замечает", re.I)),
    ("nod", re.compile(r"\b(nod|nodding|talk|talking|speaks|speaking|explains)\b|кивает|говорит|рассказывает|объясняет", re.I)),
)
_ENVIRONMENTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("forest", re.compile(r"\b(forest|woods|tree|trees)\b|лес|дерев|роща", re.I)),
    ("village", re.compile(r"\b(village|farm|cabin)\b|деревн|ферм|домик", re.I)),
    ("city", re.compile(r"\b(city|street|urban|building)\b|город|улиц|здани|улице", re.I)),
    ("lab", re.compile(r"\b(lab|laboratory|science|experiment)\b|лаборатор|эксперимент|уч[её]н", re.I)),
    ("cave", re.compile(r"\b(cave|mine|cavern|tunnel)\b|пещер|шахт|тоннел", re.I)),
    ("space", re.compile(r"\b(space|planet|spaceship|orbit)\b|космос|планет|корабл|орбит", re.I)),
    ("stage", re.compile(r"\b(stage|concert|spotlight)\b|концерт|софит|театр", re.I)),
    ("studio", re.compile(r"\b(studio|gaming|stream|podcast)\b|студи|игров|стрим|подкаст", re.I)),
)
_SCENE_HEADING = re.compile(
    r"^(?:сцена\s*\d*\s*[:—-]?|инт\.|нат\.|ext\.|int\.|scene\s*\d+\s*[:—-]?)",
    re.I,
)
_DIALOGUE = re.compile(
    r"^(?P<speaker>реплика|диалог|[A-ZА-ЯЁ][A-ZА-ЯЁa-zа-яё0-9 _-]{1,22})\s*:\s*(?P<text>.+)$",
    re.I,
)
_NON_DIALOGUE_LABELS = {
    "герой", "персонаж", "действие", "описание", "камера", "место",
    "локация", "время", "сцена", "музыка", "звук", "реплика", "диалог",
}
_CAMERA_SEQUENCE = ("wide", "medium", "close", "tracking", "low", "side", "overhead")


def _clean_text(value: str, limit: int = 150) -> str:
    value = "".join(ch for ch in value if ch >= " " or ch in "\t")
    value = " ".join(value.split()).strip(" \t-—:;")
    if len(value) <= limit:
        return value
    shortened = value[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:")
    return (shortened or value[: limit - 1]) + "…"


def _extract_caption(block: str) -> str:
    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _DIALOGUE.match(line)
        if match:
            speaker = match.group("speaker").strip().casefold()
            if speaker not in _NON_DIALOGUE_LABELS:
                return _clean_text(match.group("text"), 130)
            if speaker in {"реплика", "диалог"}:
                return _clean_text(match.group("text"), 130)
        if line.startswith(("—", "–")):
            return _clean_text(line.lstrip("—– "), 130)
        quoted = re.search(r"[«“\"](.{2,140}?)[»”\"]", line)
        if quoted:
            return _clean_text(quoted.group(1), 130)
    return ""


def _split_blocks(script: str) -> list[str]:
    lines = script.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    current: list[str] = []
    for line in lines:
        trimmed = line.strip()
        if not trimmed:
            if current:
                blocks.append("\n".join(current))
                current = []
            continue
        if _SCENE_HEADING.match(trimmed) and current:
            blocks.append("\n".join(current))
            current = []
        current.append(trimmed)
    if current:
        blocks.append("\n".join(current))

    # Ordinary prose is cut at sentence boundaries. Structured screenplay blocks
    # keep their speaker/action lines together so dialogue remains attached.
    expanded: list[str] = []
    for block in blocks:
        if "\n" in block:
            expanded.append(block)
            continue
        sentences = re.split(r"(?<=[.!?…])\s+(?=[A-ZА-ЯЁ0-9«\"—])", block)
        expanded.extend(item.strip() for item in sentences if item.strip())
    return expanded or [script.strip()]


def _first_match(text: str, patterns: tuple[tuple[str, re.Pattern[str]], ...], default: str) -> str:
    matches: list[tuple[int, str]] = []
    for name, pattern in patterns:
        match = pattern.search(text)
        if match:
            matches.append((match.start(), name))
    return min(matches, default=(0, default))[1]


def build_storyboard(script: str, duration_seconds: float) -> dict[str, Any]:
    """Build a reproducible, bounded multi-shot plan from screenplay text."""
    if not isinstance(script, str) or not script.strip() or len(script) > MAX_SCRIPT_CHARS:
        raise ValueError(f"Scenario must contain 1 to {MAX_SCRIPT_CHARS} characters")
    try:
        duration = float(duration_seconds)
    except (TypeError, ValueError) as exc:
        raise ValueError("Duration must be a number") from exc
    if not 2.0 <= duration <= 3600.0:
        raise ValueError("Scenario duration must be between 2 seconds and 1 hour")

    chunks = _split_blocks(script.strip())
    max_for_duration = max(1, int(duration // 1.5))
    chunks = chunks[: min(MAX_SHOTS, max_for_duration)]
    seed = int(hashlib.sha256(script.encode("utf-8")).hexdigest()[:8], 16)
    weights = [max(1, min(48, len(re.findall(r"\w+", chunk)))) for chunk in chunks]
    total_weight = sum(weights)
    shots: list[dict[str, Any]] = []
    elapsed = 0.0

    for index, (chunk, weight) in enumerate(zip(chunks, weights)):
        start = elapsed
        shot_duration = duration - elapsed if index == len(chunks) - 1 else duration * weight / total_weight
        elapsed += shot_duration
        camera_index = (seed + index * 3) % len(_CAMERA_SEQUENCE)
        action = _first_match(chunk, _ACTIONS, "present")
        environment = _first_match(chunk, _ENVIRONMENTS, "studio")
        low = chunk.casefold()
        expression = (
            "surprised" if re.search(r"удив|испуг|шок|surpris|shocked", low)
            else "happy" if re.search(r"рад|улыб|сме[её]т|happy|smil|laugh", low)
            else "focused" if re.search(r"сосредоточ|вниматель|ищет|focused|search", low)
            else "neutral"
        )
        shots.append({
            "index": index + 1,
            "start_seconds": round(start, 3),
            "end_seconds": round(elapsed, 3),
            "duration_seconds": round(shot_duration, 3),
            "action": action,
            "environment": environment,
            "camera": _CAMERA_SEQUENCE[camera_index],
            "expression": expression,
            "caption": _extract_caption(chunk),
        })

    return {
        "seed": seed,
        "shot_count": len(shots),
        "shots": shots,
        "unique_actions": list(dict.fromkeys(item["action"] for item in shots)),
        "unique_environments": list(dict.fromkeys(item["environment"] for item in shots)),
    }
