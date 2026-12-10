"""Deterministic orchestrator: validate, probe, and plan a studio job.

Muse makes the creative decisions once, in the manifest. This module is the
software that checks the job against the brand persona, measures the chapter
audio that Mosaic and Manim must cover, and reports exactly what is ready,
what is pending, and what is blocked - without spending a Mosaic run.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

from .manifest import load_manifest, validate_manifest

MOSAIC_ENV = ("MOSAIC_API_KEY", "MOSAIC_AGENT_ID", "MOSAIC_MOGR_NODE_ID")


def probe_duration(path: Path) -> float | None:
    try:
        out = subprocess.check_output(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "csv=p=0", str(path),
            ],
            text=True,
        )
        return round(float(out.strip()), 3)
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None


def check_brand(manifest: dict[str, Any], brand: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if manifest.get("show") != brand.get("show"):
        errors.append(f"show must be {brand.get('show')!r}")
    brand_hosts = [h.get("name") for h in brand.get("hosts", [])]
    if manifest.get("hosts") != brand_hosts:
        errors.append(f"hosts must be {brand_hosts}")
    if manifest.get("host_strip") != brand.get("host_strip"):
        errors.append(f"host_strip must be {brand.get('host_strip')}")
    if manifest.get("captions") is not brand.get("captions"):
        errors.append(f"captions must be {brand.get('captions')}")
    sting = manifest.get("music_sting") or {}
    if sting.get("status") != "baked_into_chapter_audio":
        errors.append("music sting must be baked into chapter audio before Mosaic")
    return errors


def plan_job(job_dir: str | Path, repo_root: str | Path | None = None) -> dict[str, Any]:
    job_dir = Path(job_dir)
    repo_root = Path(repo_root) if repo_root else job_dir.parents[1]
    manifest = load_manifest(job_dir / "manifest.json")
    brand_path = repo_root / str(manifest.get("brand", "brand.json"))
    brand = json.loads(brand_path.read_text(encoding="utf-8")) if brand_path.exists() else {}

    errors = validate_manifest(manifest) + check_brand(manifest, brand)
    chapters: list[dict[str, Any]] = []
    for chapter in manifest.get("chapters", []):
        audio = job_dir / str(chapter.get("audio_path", ""))
        duration = probe_duration(audio) if audio.exists() else None
        recorded = chapter.get("duration_secs")
        chapters.append(
            {
                "id": chapter.get("id"),
                "title": chapter.get("title"),
                "audio": str(chapter.get("audio_path", "")),
                "audio_exists": audio.exists(),
                "duration_secs": duration,
                "recorded_duration_secs": recorded,
                "duration_matches": (
                    duration is not None
                    and recorded is not None
                    and abs(duration - float(recorded)) < 0.1
                ),
                "sting_start_secs": chapter.get("sting_start_secs"),
                "mosaic": "pending",
                "manim": "pending",
                "merge": "pending",
            }
        )
        if not audio.exists():
            errors.append(f"{chapter.get('id')} audio missing: {audio}")
        elif duration is None:
            errors.append(f"{chapter.get('id')} audio duration unprobeable")

    mosaic_blockers = [name for name in MOSAIC_ENV if not os.environ.get(name)]
    total = round(sum(c["duration_secs"] or 0 for c in chapters), 3)
    return {
        "job_id": manifest.get("job_id"),
        "show": manifest.get("show"),
        "state": "blocked" if errors else "ready_for_mosaic_and_manim",
        "errors": errors,
        "chapter_count": len(chapters),
        "total_duration_secs": total,
        "chapters": chapters,
        "mosaic": {
            "ready": not errors and not mosaic_blockers,
            "missing_env": mosaic_blockers,
            "note": "Separate Mosaic credential set required; no run is started by planning.",
        },
        "manim": {"ready": not errors, "note": "Parameterized archetypes from the manifest."},
        "merge": "pending_mosaic_and_manim",
        "assemble_master": "pending",
        "qa": "pending",
        "youtube": "pending_approval",
    }
