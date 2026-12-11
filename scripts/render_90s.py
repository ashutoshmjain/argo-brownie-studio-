#!/usr/bin/env python3
"""Render a Brownie Studio episode in 90s-tech presentation style.

Deterministic full-frame (1920x1080) rendition parameterized by the job
manifest: teal desktop, gray beveled OS window with navy title bar,
menu/toolbar/path field, talking-points listbox on the left (active point
on a navy selection bar with a yellow cursor, completed points checked),
the per-point web image in a Paint window on the right, a small
``hosts.exe`` corner window with Argo/Brownie + microphone, a red
"animation.dll not found" error dialog (why the hosts do not lip-sync;
their mouths only blur/jitter/glitch in a flaky cycle, frozen during
the sting), a status bar
(chapter/progress) and a taskbar footer. Content leads; the dogs are
small. The colorful turn intro/title and reverse Thank-you outro from
scripts/intro_outro.py are applied on top, and the sting baked into each
chapter's audio-with-sting file provides the music transitions.

Manifest shape per chapter:
  "talking_points": [{"title", "body", "start_secs", "image_path"}, ...]
  "audio_path": "audio-with-sting/<chapter>.mp3", "duration_secs": ...

Usage:
  python3 scripts/render_90s.py <job_dir> --out <master.mp4>
      [--episode-label "Ep.3"] [--no-intro-outro]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO = Path(__file__).resolve().parent.parent
W, H = 1920, 1080
TEAL = (0, 128, 128)
GRAY = (192, 192, 192)
GRAY_DARK = (128, 128, 128)
NAVY = (0, 0, 128)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_MONO_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def font(size: int, bold: bool = False, mono: bool = False):
    path = FONT_MONO_BOLD if mono else (FONT_BOLD if bold else FONT)
    return ImageFont.truetype(path, size)


def mmss(secs: float) -> str:
    secs = max(0, int(round(secs)))
    return f"{secs // 60:02d}:{secs % 60:02d}"


def slug(text: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", text.upper()).strip("_") or "CHAPTER"


def chapter_states(chapter: dict) -> list[tuple[float, float, int | None]]:
    """(start, end, active_index) states covering the chapter.

    active_index None before the first point (all upcoming) and during the
    closing sting (all completed; render_frame distinguishes via start).
    """
    points = chapter.get("talking_points") or []
    duration = float(chapter["duration_secs"])
    sting_start = float(chapter.get("sting_start_secs") or duration)
    starts = [float(p.get("start_secs", 0)) for p in points]
    states: list[tuple[float, float, int | None]] = []
    if starts and starts[0] > 0.01:
        states.append((0.0, min(starts[0], sting_start), None))
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else sting_start
        states.append((start, max(start, min(end, sting_start)), i))
    states.append((sting_start, duration, None))
    return [(s, e, a) for s, e, a in states if e - s > 0.01]


def bevel(d: ImageDraw.ImageDraw, box, raised: bool = True, width: int = 2):
    x0, y0, x1, y1 = box
    light, dark = (WHITE, BLACK) if raised else (GRAY_DARK, WHITE)
    for i in range(width):
        d.line((x0 + i, y1 - i, x0 + i, y0 + i, x1 - i, y0 + i), fill=light)
        d.line((x1 - i, y0 + i, x1 - i, y1 - i, x0 + i, y1 - i), fill=dark)


def window(d, box, title: str):
    x0, y0, x1, y1 = box
    d.rectangle(box, fill=GRAY)
    bevel(d, box, raised=True)
    # Navy gradient title bar.
    for x in range(x0 + 4, x1 - 3):
        t = (x - x0) / max(1, x1 - x0)
        d.line((x, y0 + 4, x, y0 + 38),
               fill=(0, int(40 * t), int(128 + 60 * t)))
    d.text((x0 + 14, y0 + 8), title, font=font(26, bold=True), fill=WHITE)
    for i, glyph in enumerate(("×", "□", "_")):
        bx1 = x1 - 8 - i * 38
        bx0 = bx1 - 32
        d.rectangle((bx0, y0 + 7, bx1, y0 + 35), fill=GRAY)
        bevel(d, (bx0, y0 + 7, bx1, y0 + 35), raised=True)
        d.text(((bx0 + bx1) / 2, y0 + 20), glyph, font=font(20, bold=True),
               fill=BLACK, anchor="mm")


def cover(img: Image.Image, w: int, h: int) -> Image.Image:
    scale = max(w / img.width, h / img.height)
    resized = img.resize((round(img.width * scale), round(img.height * scale)))
    x = (resized.width - w) // 2
    y = (resized.height - h) // 2
    return resized.crop((x, y, x + w, y + h))


# Mouth/jaw patches inside the hosts.exe artwork box (1350,852)-(1648,992):
# Argo (left, facing right) and Brownie (right, facing left).
MOUTH_BOXES = ((1398, 892, 1462, 932), (1512, 892, 1576, 932))
# Flaky-mouth phase cycle: (phase, chunks). Phase 0 = clean/frozen,
# 1/2 = blurred jaw jitter, 3 = one-chunk glitch. Long phase-0 runs are
# the occasional freeze. Deliberately NOT lip sync -- see error dialog.
MOUTH_PATTERN = [(0, 2), (1, 1), (0, 1), (2, 1), (1, 1), (0, 4),
                 (3, 1), (0, 2), (2, 1), (1, 2), (0, 3), (1, 1)]
MOUTH_CHUNK_SECS = 0.2


def mouth_phase_at(elapsed: float) -> int:
    """Deterministic flaky-mouth phase for a time offset."""
    cycle = sum(n for _, n in MOUTH_PATTERN)
    pos = int(elapsed / MOUTH_CHUNK_SECS) % cycle
    for phase, n in MOUTH_PATTERN:
        if pos < n:
            return phase
        pos -= n
    return 0


def apply_flaky_mouths(img: Image.Image, phase: int) -> Image.Image:
    """Blurry, jittery mouth patches -- a flaky app, not lip sync."""
    if phase == 0:
        return img
    out = img.copy()
    for box in MOUTH_BOXES:
        patch = img.crop(box)
        if phase == 3:  # glitch: pixelate + horizontal slice offset
            small = patch.resize((patch.width // 6, patch.height // 6))
            patch = small.resize(patch.size, Image.NEAREST)
            out.paste(patch, (box[0] + 4, box[1] + 1))
            continue
        radius = 2.2 if phase == 1 else 3.2
        dy = 2 if phase == 1 else 4  # jaw-drop illusion
        patch = patch.filter(ImageFilter.GaussianBlur(radius))
        # Feathered elliptical mask so the blur has no hard rectangle edge.
        mask = Image.new("L", patch.size, 0)
        ImageDraw.Draw(mask).ellipse(
            (2, 2, patch.width - 2, patch.height - 2), fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(6))
        out.paste(patch, (box[0], box[1] + dy), mask)
    return out


def draw_error_dialog(d: ImageDraw.ImageDraw):
    """90s error dialog over hosts.exe: why there is no lip sync."""
    box = (1596, 846, 1854, 978)
    d.rectangle(box, fill=GRAY)
    bevel(d, box, raised=True)
    # Title bar (inactive gray-blue) with close glyph.
    d.rectangle((box[0] + 4, box[1] + 4, box[2] - 4, box[1] + 32),
                fill=(128, 128, 160))
    d.text((box[0] + 12, box[1] + 8), "hosts.exe - Error",
           font=font(20, bold=True), fill=WHITE)
    # Red circle-X icon.
    cx, cy, r = box[0] + 34, box[1] + 66, 20
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=(200, 0, 0),
              outline=BLACK, width=2)
    d.line((cx - 10, cy - 10, cx + 10, cy + 10), fill=WHITE, width=6)
    d.line((cx - 10, cy + 10, cx + 10, cy - 10), fill=WHITE, width=6)
    d.text((box[0] + 66, box[1] + 44), "animation.dll",
           font=font(22, bold=True, mono=True), fill=(200, 0, 0))
    d.text((box[0] + 66, box[1] + 76), "not found",
           font=font(22, bold=True, mono=True), fill=(200, 0, 0))
    # OK button (nobody ever clicks it).
    ok = (box[0] + 92, box[1] + 108, box[0] + 172, box[1] + 128)
    d.rectangle(ok, fill=GRAY)
    bevel(d, ok, raised=True)
    d.text(((ok[0] + ok[2]) / 2, (ok[1] + ok[3]) / 2), "OK",
           font=font(18, bold=True), fill=BLACK, anchor="mm")


def draw_mic(d, cx: int, cy: int):
    d.ellipse((cx - 13, cy - 34, cx + 13, cy + 8), fill=BLACK)
    d.arc((cx - 24, cy - 18, cx + 24, cy + 26), 0, 180, fill=BLACK, width=5)
    d.line((cx, cy + 26, cx, cy + 42), fill=BLACK, width=5)
    d.line((cx - 18, cy + 42, cx + 18, cy + 42), fill=BLACK, width=5)


def render_frame(manifest: dict, job_dir: Path, chapter_idx: int,
                 active: int | None, completed_all: bool,
                 elapsed: float, episode_label: str = "") -> Image.Image:
    chapter = manifest["chapters"][chapter_idx]
    points = chapter.get("talking_points") or []
    img = Image.new("RGB", (W, H), TEAL)
    d = ImageDraw.Draw(img)

    # Main OS window.
    window(d, (56, 36, 1864, 936),
           f"{manifest.get('show', 'Brownie Studio')} - "
           f"{manifest.get('title', '')}")
    d.text((76, 84), "File    Edit    View    Chapter    Help",
           font=font(26), fill=BLACK)
    # About/version imprint, top-right of the menu bar.
    d.text((1844, 86), "Brownie Studio v3.1 — Release date 1997",
           font=font(24, mono=True), fill=(64, 64, 64), anchor="ra")
    for i, label in enumerate(("< Back", "> Play", "Stop", "Refresh")):
        bx0 = 76 + i * 148
        d.rectangle((bx0, 128, bx0 + 136, 172), fill=GRAY)
        bevel(d, (bx0, 128, bx0 + 136, 172), raised=True)
        d.text((bx0 + 68, 150), label, font=font(24, bold=True),
               fill=BLACK, anchor="mm")
    d.rectangle((700, 128, 1844, 172), fill=WHITE)
    bevel(d, (700, 128, 1844, 172), raised=False)
    ep = re.sub(r"[^A-Z0-9]", "", episode_label.upper()) if episode_label else "EP"
    d.text((716, 138), f"C:\\BROWNIE\\{ep}\\{slug(chapter['title'])}.TXT",
           font=font(26, mono=True), fill=BLACK)

    # Content inset.
    d.rectangle((76, 196, 1844, 862), fill=WHITE)
    bevel(d, (76, 196, 1844, 862), raised=False)
    d.text((112, 220), f"CHAPTER {chapter_idx + 1}",
           font=font(28, mono=True), fill=NAVY)
    d.text((112, 252), chapter["title"], font=font(56, bold=True),
           fill=BLACK)
    d.line((112, 326, 900, 326), fill=TEAL, width=4)

    # Talking-points listbox.
    y = 356
    slot = 486 / max(1, len(points))
    for i, point in enumerate(points):
        is_active = active == i
        done = completed_all or (active is not None and i < active)
        if is_active:
            d.rectangle((100, y - 10, 912, y + slot - 18), fill=NAVY)
            d.polygon([(116, y + 8), (116, y + 36), (140, y + 22)],
                      fill=(255, 255, 0))
        elif done:
            d.line((112, y + 20, 124, y + 34), fill=(0, 140, 0), width=7)
            d.line((124, y + 34, 146, y + 2), fill=(0, 140, 0), width=7)
        else:
            d.text((120, y + 6), "·", font=font(36, bold=True),
                   fill=GRAY_DARK)
        title_color = WHITE if is_active else (BLACK if done else (90, 90, 90))
        body_color = (190, 205, 255) if is_active else (100, 100, 100)
        d.text((156, y), point["title"], font=font(36, bold=True),
               fill=title_color)
        d.text((156, y + 50), point.get("body", ""), font=font(28),
               fill=body_color)
        y += slot

    # Image in a Paint window, changing per point.
    show_idx = active if active is not None else (
        len(points) - 1 if completed_all else 0)
    point = points[show_idx] if points else {}
    window(d, (960, 216, 1808, 820),
           f"{slug(point.get('title', 'browser')).lower()}.bmp - Paint")
    image_path = point.get("image_path")
    if image_path and (job_dir / image_path).exists():
        pic = Image.open(job_dir / image_path).convert("RGB")
        img.paste(cover(pic, 816, 540), (976, 264))
        d = ImageDraw.Draw(img)

    # Status bar: chapter / elapsed / progress blocks.
    d.rectangle((76, 876, 1200, 922), fill=GRAY)
    bevel(d, (76, 876, 1200, 922), raised=False)
    d.text((92, 886),
           f"Ready  |  Chapter {chapter_idx + 1} of "
           f"{len(manifest['chapters'])}  |  {mmss(elapsed)}",
           font=font(26), fill=BLACK)
    d.rectangle((1212, 876, 1400, 922), fill=GRAY)
    bevel(d, (1212, 876, 1400, 922), raised=False)
    frac = min(1.0, elapsed / max(1.0, sum(
        float(c["duration_secs"]) for c in manifest["chapters"])))
    for i in range(int(frac * 10)):
        bx = 1224 + i * 17
        d.rectangle((bx, 888, bx + 12, 910), fill=NAVY)

    # Small hosts.exe corner window.
    window(d, (1330, 800, 1864, 1018), "hosts.exe")
    artwork = REPO / "assets" / "color-artwork.jpg"
    if artwork.exists():
        dogs = Image.open(artwork).convert("RGB")
        # Center crop keeps both side-profile heads, small.
        cw = dogs.width // 2
        dogs = dogs.crop(((dogs.width - cw) // 2, 0,
                          (dogs.width + cw) // 2, dogs.height))
        img.paste(cover(dogs, 298, 140), (1350, 852))
        d = ImageDraw.Draw(img)
    d.rectangle((1350, 852, 1648, 992), outline=BLACK, width=2)
    d.text((1666, 856), "ARGO", font=font(28, mono=True), fill=BLACK)
    draw_mic(d, 1706, 922)
    d.text((1666, 972), "BROWNIE", font=font(28, mono=True), fill=BLACK)
    # The joke that explains the flaky mouths: animation.dll not found.
    draw_error_dialog(d)

    # Taskbar footer.
    d.rectangle((0, 1032, W, H), fill=GRAY)
    d.line((0, 1032, W, 1032), fill=WHITE, width=2)
    d.rectangle((8, 1038, 150, 1074), fill=GRAY)
    bevel(d, (8, 1038, 150, 1074), raised=True)
    d.text((79, 1056), "Start", font=font(24, bold=True), fill=BLACK,
           anchor="mm")
    d.rectangle((162, 1038, 620, 1074), fill=GRAY)
    bevel(d, (162, 1038, 620, 1074), raised=False)
    label = manifest.get("show", "Brownie Studio")
    if episode_label:
        label += f" - {episode_label}"
    d.text((178, 1045), label, font=font(24, bold=True), fill=BLACK)
    d.rectangle((1560, 1038, 1912, 1074), fill=GRAY)
    bevel(d, (1560, 1038, 1912, 1074), raised=False)
    d.text((1576, 1046), f"BROWNIE STUDIO  {mmss(elapsed)}",
           font=font(22, mono=True), fill=BLACK)
    return img


def run(cmd: list[str]):
    subprocess.run(cmd, check=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("job_dir", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--episode-label", default="")
    ap.add_argument("--no-intro-outro", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="re-render chapter segments even if present")
    args = ap.parse_args()
    job_dir = args.job_dir
    manifest = json.loads((job_dir / "manifest.json").read_text("utf-8"))
    episode_label = args.episode_label or manifest.get("episode_label", "")

    seg_dir = job_dir / "merged-90s"
    seg_dir.mkdir(exist_ok=True)
    segments = []
    elapsed = 0.0
    for idx, chapter in enumerate(manifest["chapters"]):
        duration = float(chapter["duration_secs"])
        sting_start = float(chapter.get("sting_start_secs") or duration)
        lines: list[str] = []
        for s_idx, (start, end, active) in enumerate(chapter_states(chapter)):
            completed = active is None and start >= sting_start
            base = render_frame(manifest, job_dir, idx, active,
                                completed_all=completed,
                                elapsed=elapsed + start,
                                episode_label=episode_label)
            # One PNG per flaky-mouth phase; concat cycles them in
            # MOUTH_CHUNK_SECS slices. Frozen (phase 0) during the sting.
            variants = {}
            for phase in (0, 1, 2, 3):
                frame = seg_dir / f"{chapter['id']}-state-{s_idx}-p{phase}.png"
                apply_flaky_mouths(base, phase).save(frame)
                variants[phase] = frame
            t = start
            while t < end - 0.001:
                chunk = min(MOUTH_CHUNK_SECS, end - t)
                phase = 0 if completed else mouth_phase_at(elapsed + t)
                lines.append(f"file '{variants[phase].resolve()}'")
                lines.append(f"duration {chunk:.3f}")
                t += chunk
        lines.append(lines[-2])
        concat = seg_dir / f"{chapter['id']}-concat.txt"
        concat.write_text("\n".join(lines) + "\n", encoding="utf-8")
        seg = seg_dir / f"{chapter['id']}-90s.mp4"
        if seg.exists() and not args.force:
            segments.append(seg)
            elapsed += duration
            print(f"chapter {idx + 1}: {seg.name} (cached)")
            continue
        run(["ffmpeg", "-y", "-v", "error",
             "-f", "concat", "-safe", "0", "-i", str(concat),
             "-i", str(job_dir / chapter["audio_path"]),
             "-vf", f"fps=30,tpad=stop_mode=clone:stop_duration=2,"
                    f"trim=0:{duration},setpts=PTS-STARTPTS,format=yuv420p",
             "-map", "0:v", "-map", "1:a",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
             "-c:a", "aac", "-b:a", "160k", "-shortest", str(seg)])
        segments.append(seg)
        elapsed += duration
        print(f"chapter {idx + 1}: {seg.name} ({duration:.2f}s)")

    list_file = seg_dir / "concat-list.txt"
    list_file.write_text(
        "".join(f"file '{p.resolve()}'\n" for p in segments), encoding="utf-8")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    body = seg_dir / "body-90s.mp4"
    # Segments share codec parameters; stream-copy concat, re-encode fallback.
    res = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(list_file), "-c", "copy",
         "-movflags", "+faststart", str(body)],
        capture_output=True, text=True)
    if res.returncode != 0:
        run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
             "-i", str(list_file), "-c:v", "libx264", "-preset", "veryfast",
             "-crf", "18", "-r", "30", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart",
             str(body)])

    intro_cfg = manifest.get("intro_outro") or {}
    if intro_cfg.get("enabled") and not args.no_intro_outro:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from intro_outro import DEFAULT_TRANSITION, apply_intro_outro
        duration = apply_intro_outro(
            body, args.out, DEFAULT_TRANSITION,
            intro_hold=float(intro_cfg.get("intro_hold_secs", 7.0)),
            fade=float(intro_cfg.get("fade_secs", 2.5)),
            outro_hold=float(intro_cfg.get("outro_hold_secs", 7.0)),
            title=str(intro_cfg.get("title")
                      or manifest.get("title", "")).split("|")[0].strip(),
            outro_text=str(intro_cfg.get("outro_text", "Thank you")),
        )
    else:
        body.replace(args.out)
        duration = elapsed
    print(f"master: {args.out} ({args.out.stat().st_size} bytes, "
          f"{duration:.3f}s, expected {elapsed:.2f}s)")
    if abs(duration - elapsed) > 0.5:
        raise RuntimeError("master duration off")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
