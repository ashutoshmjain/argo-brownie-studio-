"""Manifest validation for one Argo/Brownie video job."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

HOSTS = ("Argo", "Brownie")
MANIM_ARCHETYPES = {"title", "diagram", "flow", "comparison", "timeline", "equation"}


def load_manifest(path: str | Path) -> dict[str, Any]:
    with Path(path).open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError("manifest must be a JSON object")
    return data


def validate_manifest(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []

    for field in ("title", "description", "thumbnail_text"):
        if not str(data.get(field, "")).strip():
            errors.append(f"missing {field}")

    hosts = data.get("hosts")
    if hosts != list(HOSTS):
        errors.append(f"hosts must be {list(HOSTS)}")

    if data.get("captions") is not False:
        errors.append("captions must be false")

    chapters = data.get("chapters")
    if not isinstance(chapters, list) or not 4 <= len(chapters) <= 5:
        errors.append("chapters must contain 4 or 5 items")
        return errors

    total_words = 0
    for idx, chapter in enumerate(chapters, start=1):
        prefix = f"chapter {idx}"
        if not isinstance(chapter, dict):
            errors.append(f"{prefix} must be an object")
            continue
        if not str(chapter.get("title", "")).strip():
            errors.append(f"{prefix} missing title")
        # Current layout: talking points left, web image per point right.
        # Legacy Mosaic/Manim fields are optional and validated only if present.
        points = chapter.get("talking_points")
        if not isinstance(points, list) or not 3 <= len(points) <= 5:
            errors.append(f"{prefix} talking_points must contain 3 to 5 items")
        else:
            for point_idx, point in enumerate(points, start=1):
                if not isinstance(point, dict) or not str(point.get("title", "")).strip() \
                        or not str(point.get("body", "")).strip():
                    errors.append(f"{prefix} talking point {point_idx} needs title and body")
        manim = chapter.get("manim")
        if manim is not None and (not isinstance(manim, dict)
                                  or manim.get("archetype") not in MANIM_ARCHETYPES):
            errors.append(
                f"{prefix} manim archetype must be one of {sorted(MANIM_ARCHETYPES)}"
            )

        turns = chapter.get("turns")
        if not isinstance(turns, list) or not turns:
            errors.append(f"{prefix} missing turns")
            continue
        chapter_words = 0
        for turn_idx, turn in enumerate(turns, start=1):
            if not isinstance(turn, dict):
                errors.append(f"{prefix} turn {turn_idx} must be an object")
                continue
            if turn.get("speaker") not in HOSTS:
                errors.append(f"{prefix} turn {turn_idx} speaker must be Argo or Brownie")
            text = str(turn.get("text", "")).strip()
            if not text:
                errors.append(f"{prefix} turn {turn_idx} missing text")
            chapter_words += len(text.split())
        total_words += chapter_words
        # Rough speech-rate guard: about 72-150 seconds at 150 words/minute.
        # Intro and closing chapters run shorter than the ~120s target.
        if not 180 <= chapter_words <= 375:
            errors.append(
                f"{prefix} has {chapter_words} words; expected roughly 180-375"
            )

    # Rough total guard for a 7-10 minute video.
    if not 1050 <= total_words <= 1500:
        errors.append(f"total script has {total_words} words; expected roughly 1050-1500")

    return errors
