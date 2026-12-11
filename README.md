# Argo Brownie Studio

Build a **branded video** with deterministic code. The worked example is
*Brownie Studio*: a 7–10 minute podcast hosted by Argo (golden retriever) and
Brownie (pitbull), turned into a horizontal 1920×1080 YouTube video.

This implementation is a fork and local customization of
[mdIngest](https://github.com/ashutoshmjain/mdIngest). Watch episodes in the
[Brownie Studio YouTube playlist](https://www.youtube.com/playlist?list=PLV4WvCBlZ32s).

The idea: **AI makes one creative pass; deterministic software does
everything else.** Muse writes a single structured manifest — episode title,
chapters, host script turns, talking points — and plain, testable code does
validation, chapter-audio timing, the music sting, the layout, the
intro/outro, merging, Assemble Master, and QA. No model is in the loop while
frames render, so every episode comes out with the same brand, the same
voices, the same sting, and the same layout — and a re-run is a re-run, not a
new roll of the dice.

## New tech in 90s style — Brownie Studio v3.1

The current presentation is deliberately a 90s tech video: **Brownie
Studio v3.1, release date 1997**. A dominant gray beveled OS content window
on a teal desktop, talking points as a listbox, the right-side image in a
Paint window, taskbar/status chrome — and the hosts small in a corner
`hosts.exe` window, not big dog faces. `hosts.exe` carries a red
**“animation.dll not found”** error, which is why nobody lip-syncs; the
mouths only jitter blurily, like a flaky 90s application. New tech, old UI.
See it live: [What Is the Muse Extension for Chrome? (90s UI Edition)](https://youtu.be/fQk4dhfv_hU).

## What an episode looks like

![Brownie Studio v3 UI](assets/brownie-studio-v3-ui.jpg)

- **Intro:** full-color artwork of the hosts, front-facing, gradually turning
  toward each other into side profile while the first host welcomes the
  audience — with the **episode title overlaid** (viewers clicking in from X
  or LinkedIn land directly on the presentation, so the title has to be in
  the video). The side pose then fades into the center microphone as the
  content starts rolling.
- **Body (v3.1, 90s style):** teal desktop, gray beveled OS window.
  Talking points as a listbox on the left (active point navy/yellow cursor,
  completed points checked); one bright web screenshot/image per talking
  point in a Paint window on the right, changing in sync. Hosts are small in
  a corner `hosts.exe` window with the red “animation.dll not found” error
  and flaky blurry mouth jitter. Rendered by `scripts/render_90s.py`.
- **Outro:** the intro in reverse — content fades back to the side pose, the
  hosts turn back to front-facing, and a sweet **“Thank you”** closes it.
- **No captions, no Whisper, no word-level timestamps.** Chapter audio is
  generated separately, so exact durations are known before any visual is
  rendered; the sting is baked into each chapter's audio (after a 0.25s gap)
  *before* visuals, never added at merge.

## How it works

1. **One creative pass.** Muse emits a complete job manifest (see
   `examples/manifest.example.json`): title, description, tags, 4–5 chapters,
   host script turns, talking points, and optional visual briefs.
2. **Validation.** Deterministic code checks schema, chapter word counts,
   branding, and the no-captions rule (`argo-brownie-studio validate`).
3. **Chapter audio.** Each chapter is rendered and measured exactly; only a
   failed chapter is regenerated. The sting-inclusive duration is the ground
   truth every visual follows.
4. **Visuals.** Talking-points and right-panel renderers
   (`scripts/render_talking_points.py`, `scripts/render_right_panel.py`) draw
   the white layout in sync with the audio. Manim
   (`scripts/render_manim.py`) and Mosaic (`scripts/run_mosaic_chapter.py`)
   are available when a point truly needs motion graphics — they are not the
   default.
5. **Merge + Assemble Master.** FFmpeg merges each chapter
   (`scripts/merge_chapter.py`), then Assemble Master
   (`scripts/assemble_master.py`) stitches chapters only when every chapter
   is ready, and applies the intro/outro turn transition with title/Thank-you
   overlays (`scripts/intro_outro.py`) when the manifest enables it.
6. **QA.** Deterministic checks plus one contact sheet for a single visual
   pass. Publishing (e.g. YouTube) happens only after human approval of the
   exact package.

See `docs/FLOW.md` for the full token-minimal flow.

## Make it your show: `brand.json`

Everything brand-specific lives in **`brand.json`** — it is the customization
point. To rebrand for your own hosts and show, edit:

- `show`, `opening_pattern`, `closing_pattern` — show name and sign-on/off.
- `hosts` — names, personas, voice descriptions, and voice IDs (reuse the
  same voice IDs every episode; verify reported speakers, never accept a
  silent substitution).
- `host_strip` — the names flanking the center microphone.
- `music_sting` — sting asset, duration, and placement rule (regenerate with
  `scripts/make_sting.py`; sting audio files are gitignored, so a fresh clone
  regenerates them).
- `cover_style`, `layout`, `rules` — artwork style, canvas/layout rules, and
  the standing minimalism rules.
- `intro_outro` — transition asset (`assets/turn-transition.mp4`), hold/fade
  timings, title overlay, and outro text.

Swap the artwork in `assets/` (color intro/outro artwork, turn transition)
for your own hosts, adjust `brand.json`, and the same deterministic pipeline
cuts your show.

## Install

Clone into your Muse VM (or any Linux box) and customize:

```bash
mkdir -p ~/workspace/repos   # or ~/github
git clone https://github.com/ashutoshmjain/argo-brownie-studio-.git ~/workspace/repos/argo-brownie-studio
cd ~/workspace/repos/argo-brownie-studio
```

System dependencies (Debian/Ubuntu):

```bash
sudo apt-get update
sudo apt-get install -y ffmpeg python3 python3-pip python3-venv \
  libcairo2-dev libpango1.0-dev pkg-config fonts-dejavu-core fonts-noto-core
# Optional, only for Manim scenes that render LaTeX:
# sudo apt-get install -y texlive texlive-latex-extra
```

Python dependencies (Python 3.11+):

```bash
python3 -m pip install -r requirements.txt
# manim==0.22.0, pillow, numpy, matplotlib, pyyaml, requests
python3 scripts/make_sting.py   # regenerate the sting assets (gitignored)
```

Verify and run:

```bash
ffmpeg -version | head -1
python3 --version
python3 -m manim --version
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m argo_brownie_studio.cli validate examples/manifest.example.json
```

Then customize `brand.json` and `assets/` for your hosts, write a job
manifest under `jobs/<episode>/` (job data is gitignored), and run the
pipeline per `docs/FLOW.md`.

**Secrets:** none live in this repo. Mosaic is optional; if you use it, its
API key comes from the environment (`MOSAIC_API_KEY`) or your Muse
credential store. Your Mosaic agent/node IDs are yours, not the template's:
copy `mosaic_config.example.json` to `mosaic_config.json` (gitignored) and
fill in your own, or set `MOSAIC_AGENT_ID` and `MOSAIC_MOGR_NODE_ID` in the
environment — environment wins over the local file. Never commit keys or
your real `mosaic_config.json`.

### Install prompt (paste this to your Muse)

Copy-paste this into Muse on your VM and it will set the repo up for you:

```text
Clone https://github.com/ashutoshmjain/argo-brownie-studio-.git into
~/workspace/repos/argo-brownie-studio (use ~/github if that is my convention),
then install and verify it:

1. System deps (apt): ffmpeg, python3.11+, python3-pip, python3-venv,
   libcairo2-dev, libpango1.0-dev, pkg-config, fonts-dejavu-core,
   fonts-noto-core. LaTeX (texlive) only if a Manim scene needs it.
2. pip install -r requirements.txt
   (manim==0.22.0, pillow, numpy, matplotlib, pyyaml, requests).
3. Regenerate the sting: python3 scripts/make_sting.py
4. Verify: ffmpeg -version, python3 --version, python3 -m manim --version.
5. Run the tests: PYTHONPATH=src python3 -m unittest discover -s tests -v
6. Validate the example:
   PYTHONPATH=src python3 -m argo_brownie_studio.cli validate examples/manifest.example.json
7. Read brand.json and docs/FLOW.md, then report: versions installed, test
   results, and what I should customize in brand.json/assets to rebrand the
   show for my own hosts. Do not commit any API keys; Mosaic is optional and
   its key comes from the environment only.
```

## Provenance and license

See `PROVENANCE.md` for the mdIngest derivation. Upstream is never
auto-pulled or merged — fixes are reviewed and cherry-picked. MIT licensed;
see `LICENSE`. No warranty.
