#!/usr/bin/env python3
"""Render a deterministic talking-points panel for one chapter.

The panel is a 740x740 panel-less white-board rendition: chapter title plus ordered talking
points. All points stay visible; the active point is highlighted at its
manifest start time, and the completed card holds through the sting.
This is an alternative right panel to a Mosaic render.

Manifest shape per chapter:
  "talking_points": [
    {"title": "...", "body": "...", "start_secs": 0.0}, ...
  ]

Usage: python3 scripts/render_talking_points.py <job_dir> <chapter_id>
"""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W = H = 740
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT, size)


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        words = paragraph.split()
        line = ""
        for word in words:
            trial = f"{line} {word}".strip()
            if draw.textlength(trial, font=fnt) <= max_width or not line:
                line = trial
            else:
                lines.append(line)
                line = word
        if line:
            lines.append(line)
    return lines or [""]


def render_card(title: str, points: list[dict], active: int | None) -> Image.Image:
    img = Image.new("RGB", (W, H), (255, 255, 255))
    d = ImageDraw.Draw(img)
    # Panel-less white board: text directly on pure white, no card
    # fill/border (user ruling 2026-12-09).
    # No 'TALKING POINTS' label: intent is implicit (minimalism, 2026-12-09).
    title_lines = wrap(d, title, font(40, True), 610)[:2]
    y = 92
    for line in title_lines:
        d.text((64, y), line, font=font(40, True), fill=(18, 24, 36))
        y += 48
    y += 8
    d.line((64, y, 676, y), fill=(205, 213, 226), width=2)
    y += 24

    available = 690 - y
    slot = available / max(1, len(points))
    for i, point in enumerate(points):
        is_active = active == i
        done = active is None or i < active
        if is_active:
            d.rounded_rectangle((50, y - 8, 690, y + slot - 14), 18,
                                fill=(232, 240, 248))
        cx, cy = 82, y + 15
        if done and not is_active:
            d.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=(92, 184, 130))
            d.line((cx - 5, cy, cx - 1, cy + 5), fill=(255, 255, 255), width=3)
            d.line((cx - 1, cy + 5, cx + 6, cy - 5), fill=(255, 255, 255), width=3)
        elif is_active:
            d.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=(37, 99, 235))
        else:
            d.ellipse((cx - 10, cy - 10, cx + 10, cy + 10),
                      outline=(160, 172, 190), width=3)
        title_color = (10, 14, 22) if is_active else (55, 65, 82)
        d.text((112, y), point["title"], font=font(29, True), fill=title_color)
        body_lines = wrap(d, point.get("body", ""), font(22), 540)[:2]
        by = y + 39
        for line in body_lines:
            d.text((112, by), line, font=font(22), fill=(100, 112, 130))
            by += 28
        y += slot
    return img


def main() -> int:
    job_dir = Path(sys.argv[1])
    chapter_id = sys.argv[2]
    manifest = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
    chapter = next(c for c in manifest["chapters"] if c["id"] == chapter_id)
    points = chapter.get("talking_points") or []
    if not points:
        raise ValueError(f"chapter {chapter_id} has no talking_points")
    duration = float(chapter["duration_secs"])
    sting_start = float(chapter.get("sting_start_secs") or duration)

    out_dir = job_dir / "talking-points"
    out_dir.mkdir(exist_ok=True)
    # States: one per point, then a completed card from sting start.
    starts = [float(p.get("start_secs", 0)) for p in points]
    states: list[tuple[float, float, int | None]] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else sting_start
        states.append((start, max(start, min(end, sting_start)), i))
    states.append((sting_start, duration, None))

    concat_lines: list[str] = []
    for idx, (start, end, active) in enumerate(states):
        if end - start <= 0.01:
            continue
        frame = out_dir / f"{chapter_id}-state-{idx}.png"
        render_card(chapter["title"], points, active).save(frame)
        concat_lines.append(f"file '{frame.resolve()}'")
        concat_lines.append(f"duration {end - start:.3f}")
    # ffmpeg concat demuxer needs the last file repeated.
    concat_lines.append(concat_lines[-2])
    concat = out_dir / f"{chapter_id}-concat.txt"
    concat.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    out = out_dir / f"{chapter_id}.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(concat), "-vf",
         f"fps=30,tpad=stop_mode=clone:stop_duration=2,trim=0:{duration},setpts=PTS-STARTPTS,format=yuv420p",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an", str(out)],
        check=True,
    )
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
