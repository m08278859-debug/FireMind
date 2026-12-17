"""Deterministic screenplay-to-shot planning for FireMotion.

Plain text screenplays become a bounded, structured shot list. The planner
extracts scenes, dialogue speakers, props, actions, emotional beats and camera
language. Blender receives only this validated data, never executable code.
"""
from __future__ import annotations

import hashlib
import re
from typing import Any

MAX_SCRIPT_CHARS = 8_000
MAX_SHOTS = 32

_ACTIONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("run", re.compile(r"\b(run|runs|running|sprint|sprints)\b|бежит|побежал|мчится", re.I)),
    ("jump", re.compile(r"\b(jump|jumps|jumping|leap|leaps)\b|прыгает|подпрыг|перепрыг", re.I)),
    ("fall", re.compile(r"\b(fall|falls|falling|trip|trips|stumble|stumbles)\b|падает|упал|спотыкается|оступается", re.I)),
    ("sneak", re.compile(r"\b(sneak|sneaks|sneaking|tiptoe|tiptoes)\b|крад[её]тся|пробирается тихо|подкрадывается", re.I)),
    ("open", re.compile(r"\b(open|opens|opening|unlock|unlocks)\b|открывает|открыл|открыть|распах", re.I)),
    ("collect", re.compile(r"\b(pick up|collect|collects|take|takes)\b|поднимает|подобрал|берёт|взял|забирает", re.I)),
    ("activate", re.compile(r"\b(activate|activates|press|presses|pull|pulls|switch on)\b|активирует|нажимает|нажал|включает|дёргает рычаг", re.I)),
    ("inspect", re.compile(r"\b(inspect|inspects|examines|examines|study|studies)\b|изучает|рассматривает|осматривает|проверяет", re.I)),
    ("climb", re.compile(r"\b(climb|climbs|climbing)\b|лезет|взбирается|карабкается", re.I)),
    ("hide", re.compile(r"\b(hide|hides|hiding|crouch|crouches)\b|прячется|скрывается|приседает", re.I)),
    ("sit", re.compile(r"\b(sit|sits|sitting)\b|садится|сел|сидит", re.I)),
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
_PROPS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("portal", re.compile(r"\b(portal|rift|gateway)\b|портал|разлом|врата", re.I)),
    ("door", re.compile(r"\b(door|gate|entrance)\b|двер|ворот|вход", re.I)),
    ("chest", re.compile(r"\b(chest|treasure|crate)\b|сундук|сокровищ|ящик", re.I)),
    ("computer", re.compile(r"\b(computer|terminal|monitor|screen)\b|компьютер|терминал|монитор|экран", re.I)),
    ("control", re.compile(r"\b(button|lever|switch|console|panel)\b|кнопк|рычаг|переключател|пульт|панел", re.I)),
    ("book", re.compile(r"\b(book|diary|note|letter)\b|книг|дневник|записк|письм", re.I)),
    ("vehicle", re.compile(r"\b(rocket|spaceship|vehicle|car)\b|ракета|космическ кораб|машин|транспорт", re.I)),
    ("map", re.compile(r"\b(map|blueprint|plan)\b|карт[аыу]|черт[её]ж|схема", re.I)),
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
    "герой", "главный герой", "персонаж", "действие", "описание", "камера", "место",
    "локация", "время", "сцена", "музыка", "звук",
}
_CAMERA_SEQUENCE = (
    "wide", "medium", "close", "tracking", "low", "side", "overhead",
    "over_shoulder", "crane", "orbit", "dutch",
)


def _clean_text(value: str, limit: int = 150) -> str:
    value = "".join(ch for ch in value if ch >= " " or ch in "\t")
    value = " ".join(value.split()).strip(" \t-—:;")
    if len(value) <= limit:
        return value
    shortened = value[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,;:")
    return (shortened or value[: limit - 1]) + "…"


def _extract_dialogue(block: str) -> tuple[str, str]:
    for raw_line in block.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _DIALOGUE.match(line)
        if match:
            speaker = match.group("speaker").strip()
            normalized = speaker.casefold()
            text = _clean_text(match.group("text"), 130)
            if normalized in {"реплика", "диалог"}:
                return "", text
            if normalized not in _NON_DIALOGUE_LABELS:
                return _clean_text(speaker, 24), text
        if line.startswith(("—", "–")):
            return "", _clean_text(line.lstrip("—– "), 130)
        quoted = re.search(r"[«“\"](.{2,140}?)[»”\"]", line)
        if quoted:
            return "", _clean_text(quoted.group(1), 130)
    return "", ""


def _extract_caption(block: str) -> str:
    return _extract_dialogue(block)[1]


def _split_blocks(script: str) -> list[str]:
    """Turn screenplay lines into beats while carrying the current scene heading."""
    lines = script.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    scene_heading = ""
    blocks: list[str] = []
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if _SCENE_HEADING.match(line):
            scene_heading = line
            continue
        sentences = re.split(r"(?<=[.!?…])\s+(?=[A-ZА-ЯЁ0-9«\"—])", line)
        for sentence in sentences:
            # Split temporal clauses into separate editable shots. Conjunctions
            # such as "and" are deliberately preserved to avoid breaking noun phrases.
            clauses = re.split(
                r"\s+(?:then|after that|suddenly|meanwhile|next|затем|потом|внезапно|после этого|тем временем)\s+",
                sentence,
                flags=re.I,
            )
            for clause in clauses:
                beat = clause.strip()
                if not beat:
                    continue
                blocks.append(f"{scene_heading}\n{beat}" if scene_heading else beat)
    return blocks or [script.strip()]


def _first_match(text: str, patterns: tuple[tuple[str, re.Pattern[str]], ...], default: str) -> str:
    matches: list[tuple[int, str]] = []
    for name, pattern in patterns:
        match = pattern.search(text)
        if match:
            matches.append((match.start(), name))
    return min(matches, default=(0, default))[1]


def _detect_props(text: str) -> list[str]:
    matches = [
        (match.start(), name)
        for name, pattern in _PROPS
        for match in [pattern.search(text)]
        if match
    ]
    return [name for _, name in sorted(matches)[:2]]


def _camera_for_shot(
    index: int,
    total: int,
    action: str,
    expression: str,
    speaker: str,
    environment: str,
    seed: int,
) -> str:
    if index == 0 and total > 1:
        return "wide"
    if action in {"run", "walk", "climb", "sneak"}:
        return "tracking"
    if action in {"jump", "fall", "sneak"}:
        return "low"
    if expression == "surprised" or action == "react":
        return "close"
    if speaker:
        return "over_shoulder" if (seed + index) % 2 else "close"
    if action == "present":
        return "close"
    if environment == "space":
        return "crane"
    if environment == "cave":
        return "dutch"
    return _CAMERA_SEQUENCE[(seed + index * 3) % len(_CAMERA_SEQUENCE)]


def _camera_move(action: str, camera: str, speaker: str) -> str:
    if action in {"run", "walk", "climb", "sneak"}:
        return "tracking"
    if action == "jump":
        return "crane_up"
    if action == "fall":
        return "orbit"
    if camera in {"close", "over_shoulder"} or speaker:
        return "push_in"
    if camera in {"wide", "crane"}:
        return "reveal"
    return "orbit"


def _story_beat(index: int, total: int, action: str, expression: str, speaker: str, props: list[str]) -> str:
    if index == 0:
        return "opening"
    if expression == "surprised" or action == "react":
        return "reaction"
    if props and action in {"open", "collect", "activate", "inspect"}:
        return "interaction"
    if speaker:
        return "dialogue"
    if action in {"run", "jump", "climb"}:
        return "action"
    if index == total - 1:
        return "closing"
    return "transition"


def build_storyboard(script: str, duration_seconds: float) -> dict[str, Any]:
    """Build a reproducible, screenplay-specific multi-shot plan."""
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
    speakers: list[str] = []
    elapsed = 0.0

    for index, (chunk, weight) in enumerate(zip(chunks, weights)):
        start = elapsed
        shot_duration = duration - elapsed if index == len(chunks) - 1 else duration * weight / total_weight
        elapsed += shot_duration
        action = _first_match(chunk, _ACTIONS, "present")
        environment = _first_match(chunk, _ENVIRONMENTS, "studio")
        speaker, dialogue = _extract_dialogue(chunk)
        if speaker and speaker not in speakers:
            speakers.append(speaker)
        expression = (
            "surprised" if re.search(r"удив|испуг|шок|surpris|shocked", chunk, re.I)
            else "worried" if re.search(r"тревож|нервнича|беспоко|страшно|afraid|worried|anxious", chunk, re.I)
            else "sad" if re.search(r"груст|печал|sad|sorrow", chunk, re.I)
            else "happy" if re.search(r"рад|улыб|сме[её]т|happy|smil|laugh", chunk, re.I)
            else "focused" if re.search(r"сосредоточ|вниматель|ищет|focused|search", chunk, re.I)
            else "neutral"
        )
        props = _detect_props(chunk)
        camera = _camera_for_shot(index, len(chunks), action, expression, speaker, environment, seed)
        speaker_index = min(speakers.index(speaker), 1) if speaker in speakers else 0
        caption = f"{speaker}: {dialogue}" if speaker and dialogue else dialogue
        shots.append({
            "index": index + 1,
            "start_seconds": round(start, 3),
            "end_seconds": round(elapsed, 3),
            "duration_seconds": round(shot_duration, 3),
            "action": action,
            "environment": environment,
            "camera": camera,
            "camera_move": _camera_move(action, camera, speaker),
            "expression": expression,
            "beat": _story_beat(index, len(chunks), action, expression, speaker, props),
            "speaker": speaker,
            "speaker_index": speaker_index,
            "dialogue": dialogue,
            "caption": _clean_text(caption, 150),
            "props": props,
        })

    return {
        "seed": seed,
        "shot_count": len(shots),
        "shots": shots,
        "cast": speakers[:2],
        "unique_actions": list(dict.fromkeys(item["action"] for item in shots)),
        "unique_environments": list(dict.fromkeys(item["environment"] for item in shots)),
        "unique_props": list(dict.fromkeys(prop for item in shots for prop in item["props"])),
    }
