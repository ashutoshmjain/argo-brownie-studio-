#!/usr/bin/env python3
"""Colorful turn-transition intro/outro overlay for Brownie Studio masters.

Opening: front-facing colorful Argo/Brownie gradually turn toward each
other into side profile (assets/turn-transition.mp4, time-scaled to the
intro hold) while Argo welcomes the audience and announces Brownie, then
the side-pose frame fades out into the center microphone / white
panel-less talking-points+graphics layout as content starts rolling.
Closing reverses it: layout fades to the side pose, then the transition
plays in reverse (side profile turning back to front-facing) for the
sign-off. Episode title overlays the intro artwork and "Thank you"
overlays the outro (viewers landing from X/LinkedIn see the presentation
directly, so the title must be in the video). Body and thumbnail artwork
stay dark ASCII on white; only start/end get the full colorful artwork.

Usage:
  python3 scripts/intro_outro.py <in.mp4> <out.mp4> [--transition PATH]
      [--intro-hold 7] [--fade 2.5] [--outro-hold 7] [--title TEXT]
      [--outro-text "Thank you"] [--no-outro]

Audio is stream-copied; duration is unchanged.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_TRANSITION = REPO / "assets" / "turn-transition.mp4"
# Back-compat name for assemble_master / older manifests.
DEFAULT_ARTWORK = DEFAULT_TRANSITION


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return float(out)


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _drawtext(text: str, fontsize: int, alpha_expr: str, enable: str) -> str:
    esc = (text.replace("\\", "\\\\").replace(":", "\\:")
           .replace("'", "\u2019").replace("%", "\\%"))
    return (f"drawtext=fontfile={FONT}:text='{esc}':fontsize={fontsize}"
            f":fontcolor=white:shadowcolor=black@0.6:shadowx=2:shadowy=2"
            f":x=(w-text_w)/2:y=h-150:alpha='{alpha_expr}'"
            f":enable='{enable}'")


def build_filter(duration: float, intro_hold: float = 7.0, fade: float = 2.5,
                 outro_hold: float = 7.0, outro: bool = True,
                 transition_duration: float = 10.0, title: str = "",
                 outro_text: str = "Thank you") -> str:
    """ffmpeg filtergraph: turn transition overlay, intro fade-out, outro
    fade-in + reversed transition."""
    if fade <= 0:
        raise ValueError("fade must be positive")
    if intro_hold <= 0 or outro_hold <= 0:
        raise ValueError("holds must be positive")
    if transition_duration <= 0:
        raise ValueError("transition duration must be positive")
    base = ("[1:v]scale=1920:1080:force_original_aspect_ratio=increase,"
            "crop=1920:1080,fps=30,format=rgba")
    in_scale = intro_hold / transition_duration
    intro = (f"setpts=PTS*{in_scale:.6f},"
             f"tpad=stop_mode=clone:stop_duration={fade + 1:.3f},"
             f"fade=t=out:st={intro_hold:.3f}:d={fade:.3f}:alpha=1")
    title_f = ""
    if title:
        a = (f"if(lt(t,{intro_hold:.3f}),1,"
             f"max(0,1-(t-{intro_hold:.3f})/{fade:.3f}))")
        title_f = "," + _drawtext(title, 64, a,
                                  f"lt(t,{intro_hold + fade:.3f})")
    if not outro:
        return (f"{base},{intro}[intro];"
                f"[0:v][intro]overlay=0:0:eof_action=pass{title_f}[v]")
    outro_start = max(0.0, duration - outro_hold - fade)
    out_scale = outro_hold / transition_duration
    # Reverse (side pose -> front), time-scale to outro_hold, delay to
    # outro_start+fade; fade-in runs over the frozen side-pose first frame
    # via tpad clone at the head.
    outro_f = (f"reverse,setpts=PTS*{out_scale:.6f},"
               f"tpad=start_mode=clone:start_duration={fade:.3f},"
               f"setpts=PTS+{outro_start:.3f}/TB,"
               f"fade=t=in:st={outro_start:.3f}:d={fade:.3f}:alpha=1")
    outro_text_f = ""
    if outro_text:
        a = f"min(1,max(0,(t-{outro_start:.3f})/{fade:.3f}))"
        outro_text_f = "," + _drawtext(outro_text, 72, a,
                                       f"gte(t,{outro_start:.3f})")
    return (f"{base},split=2[tr_in][tr_out];"
            f"[tr_in]{intro}[intro];"
            f"[tr_out]{outro_f}[outro];"
            f"[0:v][intro]overlay=0:0:eof_action=pass{title_f}[tmp];"
            f"[tmp][outro]overlay=0:0:eof_action=pass{outro_text_f}[v]")


def apply_intro_outro(src: Path, dst: Path,
                      transition: Path = DEFAULT_TRANSITION,
                      intro_hold: float = 7.0, fade: float = 2.5,
                      outro_hold: float = 7.0, outro: bool = True,
                      title: str = "",
                      outro_text: str = "Thank you") -> float:
    duration = probe_duration(src)
    trans_dur = probe_duration(transition)
    filt = build_filter(duration, intro_hold, fade, outro_hold, outro,
                        trans_dur, title=title, outro_text=outro_text)
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(src),
        "-i", str(transition),
        "-filter_complex", filt,
        "-map", "[v]", "-map", "0:a?",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-r", "30", "-pix_fmt", "yuv420p",
        "-c:a", "copy", "-shortest",
        "-movflags", "+faststart", str(dst),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"intro/outro render failed: {res.stderr[-2000:]}")
    return probe_duration(dst)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--transition", "--artwork", dest="transition",
                    default=str(DEFAULT_TRANSITION))
    ap.add_argument("--intro-hold", type=float, default=7.0,
                    help="seconds the turn transition plays before fading out")
    ap.add_argument("--fade", type=float, default=2.5)
    ap.add_argument("--outro-hold", type=float, default=7.0,
                    help="seconds the reversed transition plays at the end")
    ap.add_argument("--title", default="",
                    help="episode title overlaid on the intro artwork")
    ap.add_argument("--outro-text", default="Thank you")
    ap.add_argument("--no-outro", action="store_true")
    args = ap.parse_args()
    dur = apply_intro_outro(Path(args.src), Path(args.dst),
                            Path(args.transition),
                            args.intro_hold, args.fade, args.outro_hold,
                            outro=not args.no_outro, title=args.title,
                            outro_text=args.outro_text)
    print(f"intro/outro: {args.dst} ({dur:.3f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
