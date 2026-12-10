#!/usr/bin/env python3
"""Merge one chapter into the long-form review layout (1920x1080).

Layout: pure-white canvas, host strip (1920x120, white, dark chrome) with the two host names from
brand.json/manifest centered over their panels and a blinking microphone
icon in the middle; left panel 740x740 at (220,130); right panel 740x740
at (960,130); show name in the footer area. Current layout is talking
points left and a bright web image per point right; legacy chapters use
Manim left and Mosaic right. No captions. Audio is the
sting-inclusive chapter audio ground zero, used in full; no music is
added at merge (the sting is already baked into the chapter audio).

Usage: python3 scripts/merge_chapter.py <job_dir> <chapter_id>
"""
from __future__ import annotations

import fcntl
import hashlib
import math
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
W, H = 1920, 1080
STRIP_H = 120
PANEL = 740
LEFT_X, RIGHT_X, PANEL_Y = 220, 960, 130
HOST_FONT_PX = 20  # same as footer: chrome stays background, content leads
FOOTER_FONT_PX = 20
MIC_BOTTOM_Y = STRIP_H // 2 + 37  # microphone base; host names sit on this line
FOOTER_Y = PANEL_Y + PANEL + 45  # clear of player controls at frame bottom
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
]


def font(size: int) -> ImageFont.FreeTypeFont:
    for cand in FONT_CANDIDATES:
        if Path(cand).exists():
            return ImageFont.truetype(cand, size)
    return ImageFont.load_default()


def draw_microphone(draw: ImageDraw.ImageDraw, cx: float, cy: float, s: float, level: int = 245) -> None:
    """Draw a classic studio microphone icon centered at (cx, cy).

    s is a scale factor; the icon is ~76*s tall. Drawn at supersample
    resolution by the caller, so coordinates here are in final pixels * s.
    """
    # Dark mic on white; level inverts so blink runs near-black <-> light gray.
    ink = 255 - level
    white = (ink, ink, ink, 255)
    dark = (255, 255, 255, 255)
    # Capsule (mic head): rounded rectangle.
    cap_w, cap_h = 34 * s, 52 * s
    cap_top = cy - 38 * s
    draw.rounded_rectangle(
        [cx - cap_w / 2, cap_top, cx + cap_w / 2, cap_top + cap_h],
        radius=cap_w / 2, fill=white,
    )
    # Grille lines across the capsule.
    for i in range(4):
        gy = cap_top + (12 + i * 9) * s
        draw.line([cx - cap_w / 2 + 5 * s, gy, cx + cap_w / 2 - 5 * s, gy],
                  fill=dark, width=max(1, round(3 * s)))
    # Cradle: U-shaped arc holding the capsule from below.
    r = 30 * s
    arc_cy = cap_top + cap_h - 14 * s
    draw.arc([cx - r, arc_cy - r, cx + r, arc_cy + r],
             start=15, end=165, fill=white, width=max(1, round(5 * s)))
    # Stem and base.
    stem_top = arc_cy + r - 2 * s
    stem_bot = cy + 34 * s
    draw.line([cx, stem_top, cx, stem_bot], fill=white,
              width=max(1, round(5 * s)))
    draw.line([cx - 22 * s, stem_bot + 3 * s, cx + 22 * s, stem_bot + 3 * s],
              fill=white, width=max(1, round(5 * s)))


def build_background(hosts: list[str], show: str, out: Path | None, mic_level: int = 245):
    ss = 3  # supersample for clean edges
    img = Image.new("RGB", (W * ss, H * ss), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    name_font = font(HOST_FONT_PX * ss)
    centers = [LEFT_X + PANEL // 2, RIGHT_X + PANEL // 2]
    for name, cx in zip(hosts, centers):
        draw.text((cx * ss, MIC_BOTTOM_Y * ss), name.upper(),
                  font=name_font, fill=(70, 78, 92), anchor="mb")
    draw_microphone(draw, (W // 2) * ss, (STRIP_H // 2) * ss, ss, mic_level)
    if show:
        footer_y = FOOTER_Y
        draw.text(((W // 2) * ss, footer_y * ss), show.upper(),
                  font=font(FOOTER_FONT_PX * ss), fill=(70, 78, 92), anchor="mm")
    img = img.resize((W, H), Image.LANCZOS)
    if out is not None:
        img.save(out)
    return img


def build_background_loop(hosts: list[str], show: str, out: Path) -> Path:
    """1.6s background loop with a blinking (bright/dim) microphone."""
    fps, period = 30, 1.6
    frames = int(fps * period)
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-pix_fmt", "yuv420p", str(out)],
        stdin=subprocess.PIPE)
    for i in range(frames):
        phase = 0.5 + 0.5 * math.sin(2 * math.pi * i / frames)
        level = int(80 + 165 * phase)
        img = build_background(hosts, show, None, mic_level=level)
        proc.stdin.write(img.tobytes())
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("background loop encode failed")
    return out


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return float(out)


def find_mosaic(job_dir: Path, chapter: dict) -> Path:
    if chapter.get("mosaic_path"):
        p = job_dir / chapter["mosaic_path"]
        if p.exists():
            return p
    matches = sorted((job_dir / "mosaic").glob(f"{chapter['id']}-mosaic-*.mp4"))
    if not matches:
        raise FileNotFoundError(f"no Mosaic output for chapter {chapter['id']}")
    return matches[-1]


def main() -> int:
    job_dir = Path(sys.argv[1])
    chapter_id = sys.argv[2]
    manifest = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
    chapter = next(c for c in manifest["chapters"] if c["id"] == chapter_id)

    hosts = manifest.get("host_strip") or []
    show = manifest.get("show", "")
    brand_path = ROOT / manifest.get("brand", "brand.json")
    if brand_path.exists():
        brand = json.loads(brand_path.read_text(encoding="utf-8"))
        hosts = brand.get("host_strip") or hosts
        show = brand.get("show") or show
    if len(hosts) != 2:
        raise ValueError(f"expected exactly 2 host strip names, got {hosts}")

    duration = float(chapter["duration_secs"])
    audio = job_dir / chapter["audio_path"]
    if chapter.get("talking_points"):
        left = job_dir / chapter.get("talking_points_path",
                                     f"talking-points/{chapter_id}.mp4")
        right = job_dir / chapter.get("right_panel_path",
                                      f"right-panel/{chapter_id}.mp4")
        legacy = False
    else:
        left = job_dir / chapter["manim_path"]
        right = find_mosaic(job_dir, chapter)
        legacy = True
    for p in (left, right, audio):
        if not p.exists():
            raise FileNotFoundError(p)

    merged_dir = job_dir / "merged"
    merged_dir.mkdir(exist_ok=True)
    background = build_background_loop(hosts, show, merged_dir / "background-loop.mp4")
    out = merged_dir / f"{chapter_id}-merged.mp4"

    panel = (
        f"fps=30,scale={PANEL}:{PANEL}:force_original_aspect_ratio=increase,"
        f"crop={PANEL}:{PANEL},tpad=stop_mode=clone:stop_duration=15,"
        f"trim=0:{duration},setpts=PTS-STARTPTS"
    )
    cover = ",drawbox=0:665:740:75:white:t=fill" if legacy else ""
    filtergraph = (
        f"[0:v]trim=0:{duration},setpts=PTS-STARTPTS[bg];"
        f"[1:v]{panel}{cover}[left];"
        f"[2:v]{panel}[right];"
        f"[bg][left]overlay={LEFT_X}:{PANEL_Y}[tmp];"
        f"[tmp][right]overlay={RIGHT_X}:{PANEL_Y},format=yuv420p[v]"
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-stream_loop", "-1", "-i", str(background),
            "-i", str(left),
            "-i", str(right),
            "-i", str(audio),
            "-filter_complex", filtergraph,
            "-map", "[v]", "-map", "3:a",
            "-t", str(duration),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-r", "30",
            "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart",
            str(out),
        ],
        check=True,
    )

    merged_duration = probe_duration(out)
    fields = {
        "merged_path": str(out.relative_to(job_dir)),
        "merged_duration_secs": round(merged_duration, 3),
        "merged_sha256": sha256(out),
    }
    if legacy:
        fields["mosaic_path"] = str(right.relative_to(job_dir))
    else:
        fields["talking_points_path"] = str(left.relative_to(job_dir))
        fields["right_panel_path"] = str(right.relative_to(job_dir))
    # Locked merge-on-save so parallel merges cannot clobber each other.
    with (job_dir / ".manifest.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
        for c in current["chapters"]:
            if c["id"] == chapter_id:
                c.update(fields)
        (job_dir / "manifest.json").write_text(
            json.dumps(current, indent=2) + "\n", encoding="utf-8")
        status_path = job_dir / "status.json"
        if status_path.exists():
            status = json.loads(status_path.read_text(encoding="utf-8"))
            for entry in status.get("chapters", []):
                if entry.get("id") == chapter_id:
                    entry["merge"] = "ready"
            status_path.write_text(
                json.dumps(status, indent=2) + "\n", encoding="utf-8")

    print(f"merged: {out} ({out.stat().st_size} bytes, {merged_duration:.3f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
