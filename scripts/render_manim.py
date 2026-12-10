"""Render parameterized Manim chapters from a job manifest.

One deterministic scene per chapter: white-on-black, 740x740, elements
revealed across the speech span and held through the music sting, so the
Manim pane covers exactly the sting-inclusive chapter duration that Mosaic
also covers. No bespoke code per chapter - archetype + parameters only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def chapter_lines(chapter: dict) -> list[str]:
    params = chapter.get("manim", {}).get("parameters", {})
    archetype = chapter.get("manim", {}).get("archetype")
    if archetype == "comparison":
        lines = [params.get("left_label", ""), *params.get("left_items", [])]
        lines += [params.get("right_label", ""), *params.get("right_items", [])]
        return [line for line in lines if line]
    if archetype == "flow":
        return [*params.get("nodes", []), params.get("caption", "")]
    if archetype == "diagram":
        return [params.get("center", ""), *params.get("branches", [])]
    return [chapter.get("title", "")]


SCENE_SOURCE = '''
import json
import os

from manim import *

config.pixel_width = 740
config.pixel_height = 740
config.frame_width = 8.0
config.frame_height = 8.0
config.background_color = "#000000"
config.frame_rate = 30


class ChapterScene(Scene):
    def construct(self):
        spec = json.loads(os.environ["CHAPTER_SPEC"])
        duration = float(spec["duration_secs"])
        sting_start = float(spec.get("sting_start_secs") or duration)
        title = Text(spec["title"], font_size=34, weight=BOLD, color=WHITE)
        if title.width > 7.2:
            title.scale_to_fit_width(7.2)
        title.to_edge(UP, buff=0.45)
        footer = Text("BROWNIE STUDIO", font_size=16, color=WHITE)
        footer.set_opacity(0.6)
        footer.to_edge(DOWN, buff=0.35)
        self.play(FadeIn(title, shift=DOWN * 0.2), FadeIn(footer), run_time=1.5)

        lines = spec["lines"]
        rows = VGroup()
        for line in lines:
            text = Text(line, font_size=27, color=WHITE)
            if text.width > 6.8:
                text.scale_to_fit_width(6.8)
            rows.add(text)
        rows.arrange(DOWN, aligned_edge=LEFT, buff=0.42)
        if rows.height > 5.2:
            rows.scale_to_fit_height(5.2)
        rows.next_to(title, DOWN, buff=0.55).to_edge(LEFT, buff=0.7)

        # Reveal across the speech span; hold through the sting.
        reveal_span = max(4.0, sting_start - 4.0)
        per_line = reveal_span / max(1, len(lines))
        elapsed = 1.5
        for row in rows:
            anim = min(1.2, per_line * 0.4)
            self.play(FadeIn(row, shift=RIGHT * 0.25), run_time=anim)
            elapsed += anim
            wait = per_line - anim
            if wait > 0:
                self.wait(wait)
                elapsed += wait
        remaining = duration - elapsed
        if remaining > 0.6:
            self.wait(remaining - 0.6)
            self.play(FadeOut(rows), FadeOut(title), run_time=0.6)
        elif remaining > 0:
            self.wait(remaining)
'''


def render_chapter(job_dir: Path, chapter: dict, python: str) -> Path:
    out_dir = job_dir / "manim"
    out_dir.mkdir(exist_ok=True)
    scene_file = out_dir / f"{chapter['id']}_scene.py"
    scene_file.write_text(SCENE_SOURCE, encoding="utf-8")
    spec = {
        "title": chapter["title"],
        "lines": chapter_lines(chapter),
        "duration_secs": chapter["duration_secs"],
        "sting_start_secs": chapter.get("sting_start_secs"),
    }
    env = dict(os.environ, CHAPTER_SPEC=json.dumps(spec))
    media_dir = out_dir / "media"
    subprocess.run(
        [
            python, "-m", "manim", "render", "--format=mp4",
            "--media_dir", str(media_dir), "-o", chapter["id"],
            str(scene_file), "ChapterScene",
        ],
        check=True, env=env, capture_output=True, text=True,
    )
    rendered = next(media_dir.rglob(f"{chapter['id']}.mp4"))
    final = out_dir / f"{chapter['id']}.mp4"
    # Pad/trim to the exact sting-inclusive chapter duration.
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error", "-i", str(rendered),
            "-vf", f"tpad=stop_mode=clone:stop_duration=2,trim=duration={chapter['duration_secs']},setpts=PTS-STARTPTS",
            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(final),
        ],
        check=True,
    )
    return final


def main() -> int:
    job_dir = Path(sys.argv[1])
    only = sys.argv[2] if len(sys.argv) > 2 else None
    python = sys.argv[3] if len(sys.argv) > 3 else sys.executable
    manifest = json.loads((job_dir / "manifest.json").read_text(encoding="utf-8"))
    for chapter in manifest["chapters"]:
        if only and chapter["id"] != only:
            continue
        out = render_chapter(job_dir, chapter, python)
        print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
