#!/usr/bin/env python3
"""Render the bright web-image right panel for one chapter.

Each talking point carries a downloaded local image (image_path, relative
to the job dir) plus provenance (image_source_url / image_page_url).
Images change in sync with the left talking-points highlight; the last
image holds through the sting.

Usage: python3 scripts/render_right_panel.py <job_dir> <chapter_id>
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageOps

W = H = 740
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def render_card(image_path: Path, label: str) -> Image.Image:
    img = Image.open(image_path).convert("RGB")
    img = ImageOps.contain(img, (W, 620), method=Image.LANCZOS)
    img = ImageEnhance.Brightness(img).enhance(1.06)
    img = ImageEnhance.Color(img).enhance(1.10)
    card = Image.new("RGB", (W, H), (255, 255, 255))  # pure-white canvas, panel-less
    card.paste(img, ((W - img.width) // 2, (620 - img.height) // 2))
    d = ImageDraw.Draw(card)
    d.text((36, 648), label, font=ImageFont.truetype(FONT_BOLD, 34),
           fill=(18, 24, 36))
    # No 'Web screenshot / image' caption: intent is implicit (minimalism).
    return card


def main() -> int:
    job_dir = Path(sys.argv[1])
    chapter_id = sys.argv[2]
    manifest = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
    chapter = next(c for c in manifest["chapters"] if c["id"] == chapter_id)
    points = chapter.get("talking_points") or []
    if not points:
        raise ValueError(f"chapter {chapter_id} has no talking_points")
    duration = float(chapter["duration_secs"])

    out_dir = job_dir / "right-panel"
    out_dir.mkdir(exist_ok=True)
    starts = [float(p.get("start_secs", 0)) for p in points]
    concat_lines: list[str] = []
    for i, point in enumerate(points):
        start = starts[i]
        end = starts[i + 1] if i + 1 < len(starts) else duration
        if end - start <= 0.01:
            continue
        image_path = job_dir / point["image_path"]
        if not image_path.exists():
            raise FileNotFoundError(image_path)
        frame = out_dir / f"{chapter_id}-state-{i}.png"
        render_card(image_path, point["title"]).save(frame)
        concat_lines.append(f"file '{frame.resolve()}'")
        concat_lines.append(f"duration {end - start:.3f}")
    concat_lines.append(concat_lines[-2])
    concat = out_dir / f"{chapter_id}-concat.txt"
    concat.write_text("\n".join(concat_lines) + "\n", encoding="utf-8")

    out = out_dir / f"{chapter_id}.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(concat), "-vf",
         f"fps=30,tpad=stop_mode=clone:stop_duration=2,trim=0:{duration},"
         "setpts=PTS-STARTPTS,format=yuv420p",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-an", str(out)],
        check=True,
    )
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
