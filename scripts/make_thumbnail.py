#!/usr/bin/env python3
"""Make the Brownie Studio ASCII thumbnail (1280x720).

Dark-on-white ASCII side-pose Argo (golden retriever, left, facing
right) and Brownie (pitbull, right, facing left), headphones, no
individual microphones, one shared center microphone echoing the host
strip, terminal-style title fitted to width.

Usage: python3 scripts/make_thumbnail.py <base_image> <title> <out_png>
"""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

CHARS = " .:-=+*#%@"
MONO_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def ascii_panel(draw, crop, x0, y0):
    cols, rows = 76, 58
    small = ImageOps.autocontrast(crop.resize((cols, rows)), cutoff=0.5)
    font = ImageFont.truetype(MONO_BOLD, 11)
    for y in range(rows):
        line = "".join(
            CHARS[min(9, int(((small.getpixel((x, y)) / 255) ** 0.62) * 10))]
            for x in range(cols)
        )
        draw.text((x0, y0 + y * 8.2), line, font=font, fill=(30, 34, 42))


def main() -> int:
    base, title, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    src = Image.open(base).convert("L")
    w, h = src.size
    img = Image.new("RGB", (1280, 720), (255, 255, 255))
    d = ImageDraw.Draw(img)
    ascii_panel(d, src.crop((0, 0, int(w * 0.46), h)), 35, 70)
    ascii_panel(d, src.crop((int(w * 0.54), 0, w, h)), 745, 70)
    # Shared center microphone, same motif as the host strip.
    cx, top = 640, 105
    d.rounded_rectangle((cx - 58, top, cx + 58, top + 205), radius=58,
                        fill=(18, 22, 30))
    for i in range(6):
        y = top + 38 + i * 27
        d.line((cx - 42, y, cx + 42, y), fill=(255, 255, 255), width=7)
    d.arc((cx - 92, top + 105, cx + 92, top + 330), start=15, end=165,
          fill=(18, 22, 30), width=13)
    d.line((cx, top + 318, cx, top + 405), fill=(18, 22, 30), width=13)
    d.line((cx - 70, top + 412, cx + 70, top + 412),
           fill=(18, 22, 30), width=13)
    label = ImageFont.truetype(MONO_BOLD, 24)
    d.text((250, 28), "ARGO", font=label, fill=(70, 78, 92), anchor="ma")
    d.text((1030, 28), "BROWNIE", font=label, fill=(70, 78, 92), anchor="ma")
    d.rectangle((0, 600, 1280, 720), fill=(255, 255, 255))
    d.line((0, 600, 1280, 600), fill=(205, 213, 226), width=2)
    size = 54
    while size > 20:
        font = ImageFont.truetype(MONO_BOLD, size)
        if d.textlength(title, font=font) <= 1190:
            break
        size -= 2
    d.text((44, 632), title, font=font, fill=(18, 22, 30))
    img.save(out)
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
