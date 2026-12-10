#!/usr/bin/env python3
"""Assemble the master video from merged chapter segments only.

Usage: python3 scripts/assemble_master.py <job_dir> [--intro-outro]

Concatenates merged/<chapter>-merged.mp4 in manifest order with the
concat demuxer (stream copy); falls back to re-encode if stream copy
fails or the result duration is off. Verifies total duration against
the sum of chapter durations. Final chapter sting is kept in full.

Intro/outro: when the manifest carries "intro_outro": {"enabled": true,
"intro_hold_secs": 7, "fade_secs": 2.5, "outro_hold_secs": 7} (or
--intro-outro is passed), the colorful turn-transition overlay from
scripts/intro_outro.py is applied to the assembled master: front-facing
Argo/Brownie turn to side profile over Argo's welcome, fade into the
microphone/layout, and reverse for the closing. Duration is unchanged.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return float(out)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    job_dir = Path(sys.argv[1])
    manifest = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
    segments = []
    expected = 0.0
    for chapter in manifest["chapters"]:
        merged = chapter.get("merged_path")
        if not merged:
            raise FileNotFoundError(f"chapter {chapter['id']} has no merged_path")
        path = job_dir / merged
        if not path.exists():
            raise FileNotFoundError(path)
        segments.append(path)
        expected += float(chapter["duration_secs"])

    master_dir = job_dir / "master"
    master_dir.mkdir(exist_ok=True)
    out = master_dir / f"{manifest.get('job_id', job_dir.name)}-master.mp4"
    list_file = master_dir / "concat-list.txt"
    list_file.write_text(
        "".join(f"file '{p.resolve()}'\n" for p in segments), encoding="utf-8")

    def run(cmd: list[str]) -> bool:
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            print(res.stderr[-2000:], file=sys.stderr)
            return False
        return True

    ok = run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
              "-i", str(list_file), "-c", "copy",
              "-movflags", "+faststart", str(out)])
    duration = probe_duration(out) if ok and out.exists() else 0.0
    if not ok or abs(duration - expected) > 0.5:
        print("stream copy failed or duration off; re-encoding", file=sys.stderr)
        ok = run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
                  "-i", str(list_file),
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                  "-r", "30", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-b:a", "160k",
                  "-movflags", "+faststart", str(out)])
        if not ok:
            raise RuntimeError("assemble master failed")
        duration = probe_duration(out)

    if abs(duration - expected) > 0.5:
        raise RuntimeError(
            f"master duration {duration:.3f}s vs expected {expected:.2f}s")

    intro_cfg = manifest.get("intro_outro") or {}
    if intro_cfg.get("enabled") or "--intro-outro" in sys.argv[2:]:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from intro_outro import DEFAULT_TRANSITION, apply_intro_outro
        transition = Path(intro_cfg.get("transition",
                                       intro_cfg.get("artwork",
                                                     DEFAULT_TRANSITION)))
        if not transition.is_absolute():
            transition = Path(__file__).resolve().parent.parent / transition
        tmp = out.with_suffix(".intro-outro.mp4")
        duration = apply_intro_outro(
            out, tmp, transition,
            intro_hold=float(intro_cfg.get("intro_hold_secs", 7.0)),
            fade=float(intro_cfg.get("fade_secs", 2.5)),
            outro_hold=float(intro_cfg.get("outro_hold_secs", 7.0)),
            title=str(intro_cfg.get("title")
                      or manifest.get("title", "")).split("|")[0].strip(),
            outro_text=str(intro_cfg.get("outro_text", "Thank you")),
        )
        tmp.replace(out)
        if abs(duration - expected) > 0.5:
            raise RuntimeError(
                f"intro/outro master duration {duration:.3f}s vs "
                f"expected {expected:.2f}s")
        manifest["intro_outro_applied"] = True

    manifest["master_path"] = str(out.relative_to(job_dir))
    manifest["master_duration_secs"] = round(duration, 3)
    manifest["master_sha256"] = sha256(out)
    (job_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    status_path = job_dir / "status.json"
    if status_path.exists():
        status = json.loads(status_path.read_text(encoding="utf-8"))
        status["assemble_master"] = "ready"
        status_path.write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")

    print(f"master: {out} ({out.stat().st_size} bytes, {duration:.3f}s, "
          f"expected {expected:.2f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
