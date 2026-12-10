"""Tests for spec H2 composite assembler (defect-specs/deepdive-spec-h2-composite-assembler.md).

Ports the trial's proven behavior as the oracle: karaoke caption builder
(gen_v6/gen_full build_ass), exact filter graph (build_v6/build_full),
concat list (mkconcat scripts), segments-ground-zero timing, run-freshness
rule, and the caption/kill guardrails (no static-band fallback, kill rule
stands via spec_h).
"""
import sys
import unittest
from pathlib import Path

DDMA_DIR = Path(__file__).resolve().parent.parent
if str(DDMA_DIR) not in sys.path:
    sys.path.insert(0, str(DDMA_DIR))

import spec_h2_composite_assembler as H2


def _words(n=10, start=0.0, step=0.5):
    return [(start + i * step, start + (i + 1) * step, f"w{i}") for i in range(n)]


class TestFrameContract(unittest.TestCase):
    def test_fixed_frame(self):
        spec = H2.composite_frame_spec()
        self.assertEqual(spec["frame"], (1920, 1080))
        self.assertEqual(spec["host_strip"]["size"], (1920, 120))
        self.assertEqual(spec["host_strip"]["loop_s"], 3.0)
        self.assertEqual(spec["host_strip"]["name_centers_x"], (590, 1330))

    def test_pane_geometry(self):
        spec = H2.composite_frame_spec()
        self.assertEqual(spec["middle_band"]["origins"]["art"], (220, 130))
        self.assertEqual(spec["middle_band"]["origins"]["mosaic"], (960, 130))
        self.assertIsNone(spec["captions_band"])


class TestGroundZero(unittest.TestCase):
    def test_duration_from_segments_not_span(self):
        clip = {"segments": [{"duration": 17.41}, {"duration": 10.0}],
                "start": 0, "end": 134.18, "duration": 149.84,
                "audio_duration": 999.0, "rendered_duration": 999.0}
        self.assertAlmostEqual(H2.clip_ground_zero_duration(clip), 27.41)
        self.assertNotEqual(H2.clip_ground_zero_duration(clip),
                            clip["audio_duration"])

    def test_fresh_run_passes(self):
        clip = {"num": 0, "segments": [{"duration": 1.0}]}
        self.assertTrue(H2.check_run_freshness(
            clip, H2.segments_hash(clip["segments"])))

    def test_edited_segments_flag_stale(self):
        clip = {"num": 0, "segments": [{"duration": 1.0}]}
        with self.assertRaises(H2.StaleRun):
            H2.check_run_freshness(clip, "deadbeef" * 4)


class TestCaptions(unittest.TestCase):
    def test_karaoke_highlights_current_word(self):
        text, nev, first, last = H2.build_caption_ass(
            0, _words(6, 0.0, 0.5), 10.0)
        self.assertIn(H2.YEL + "w0" + H2.WHT, text)
        self.assertIn("Fontsize", text)  # explicit fontsize (trial dark-red bug)
        self.assertIn("PlayResX: 1920", text)
        self.assertEqual(nev, 6)  # one line, one event per word

    def test_first_event_fill_and_hold(self):
        text, nev, first, last = H2.build_caption_ass(
            0, _words(4, 2.0, 0.5), 10.0)
        self.assertEqual(first, 0.0)
        self.assertEqual(last, 10.0)  # held to duration

    def test_proper_name_fix(self):
        text, _, _, _ = H2.build_caption_ass(
            0, [(0.0, 0.5, "Conravelli")], 5.0)
        self.assertIn("Connes-Rovelli", text)

    def test_missing_captions_is_reported_exception(self):
        with self.assertRaises(H2.CaptionDataMissing):
            H2.build_caption_ass(3, [], 87.166)


class TestSegmentBuild(unittest.TestCase):
    def test_filter_graph_exact(self):
        f = H2.segment_filter(0, 21)
        self.assertIn("[1:v]setsar=1[art]", f)
        self.assertIn("[2:v]scale=740:740,setsar=1[mos]", f)
        self.assertIn("[base][art]overlay=220:130[tl]", f)
        self.assertIn("[tl][mos]overlay=960:130,", f)
        self.assertNotIn("subtitles=", f)
        self.assertNotIn("caps_", f)
        self.assertIn("format=yuv420p[v]", f)
        self.assertNotIn("crop", f)

    def test_filter_graph_center_footer_text(self):
        # Per-clip center footer: "N/total" with N = the clip's
        # on-screen part number (249 parts are 0-based); clip 0
        # (the intro) shows no center text.
        self.assertIn("text=''", H2.segment_filter(0, 21))
        self.assertIn("text='1/21'", H2.segment_filter(1, 21))
        self.assertIn("text='9/21'", H2.segment_filter(9, 21))
        self.assertIn("text='20/21'", H2.segment_filter(20, 21))
        self.assertIn("x=(w-text_w)/2", H2.segment_filter(0, 21))
        self.assertIn("fontsize=14", H2.segment_filter(0, 21))
        self.assertIn("fontcolor=0x888888", H2.segment_filter(0, 21))
        with self.assertRaises(ValueError):
            H2.segment_filter(0, 0)
        with self.assertRaises(ValueError):
            H2.build_segment_cmd("249", 0, {}, 10.0, "o.mp4")

    def test_missing_run_id_refuses_substitution(self):
        with self.assertRaises(ValueError):
            H2.resolve_segment_inputs("249", 3, "", "art.mp4", "hub",
                                      "chrome.png", "strip.mp4")

    def test_missing_manim_pane_not_ready(self):
        with self.assertRaises(H2.ManimPaneMissing):
            H2.resolve_segment_inputs("249", 3, "abc123",
                                      "no-such-art.mp4", "hub",
                                      "chrome.png", "strip.mp4")

    def test_concat_list(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            r = H2.write_concat_list(["a.mp4", "b.mp4"],
                                     str(Path(td) / "concat.txt"))
            self.assertEqual(r["segments"], 2)
            self.assertIn("DTS", r["joint_note"])

    def test_retrigger_sides(self):
        r = H2.plan_retrigger("249", 3, "manim", 87.166, 87.166)
        self.assertEqual(r["untouched_side"], "mosaic")
        with self.assertRaises(ValueError):
            H2.plan_retrigger("249", 3, "manim", 87.166, 90.0)

    def test_design_plan_one_call_per_clip(self):
        r = H2.plan_design_artifacts([{"clip": 0}, {"clip": 1}])
        self.assertEqual(len(r["jobs"]), 2)
        self.assertFalse(r["jobs"][0]["per_beat"])


class TestEpisode249DurationPin(unittest.TestCase):
    """Pin the episode-249 fresh-assembly total to the run-file oracle.

    The 21 per-clip run durations below are the ffprobe format=duration
    values of the REAL hub run artifacts (episode 249, read-only probe).
    The assembler's fresh-assembly total (run-file probe per clip) must
    match the oracle total 1883.689 s within 0.05 s. Skips when the hub
    root or any run file is absent (environmental, not a code failure).
    """
    EP = "249"
    # Per-clip oracle durations, clip order 0..20 (ffprobe, 3 dp).
    ORACLE_CLIP_DURATIONS = [
        144.300, 120.733, 112.666, 87.166, 89.467, 94.966, 81.067,
        74.267, 91.533, 75.700, 76.866, 77.533, 78.200, 78.200,
        98.633, 74.167, 88.200, 77.066, 68.000, 63.066, 131.867,
    ]
    ORACLE_TOTAL = 1883.689
    TOLERANCE_S = 0.05

    def test_oracle_clip_durations_sum(self):
        # Rounded (3 dp) per-clip oracles: their sum carries rounding
        # error, so pin it to the oracle total within tolerance, and pin
        # the 21 caller-given run durations to 1883.69 within 1 cent.
        total = sum(self.ORACLE_CLIP_DURATIONS)
        self.assertEqual(len(self.ORACLE_CLIP_DURATIONS), 21)
        self.assertLessEqual(abs(total - self.ORACLE_TOTAL),
                             self.TOLERANCE_S)
        caller_given = [144.30, 120.73, 112.67, 87.17, 89.47, 94.97,
                        81.07, 74.27, 91.53, 75.70, 76.87, 77.53, 78.20,
                        78.20, 98.63, 74.17, 88.20, 77.07, 68.00, 63.07,
                        131.87]
        self.assertEqual(len(caller_given), 21)
        self.assertAlmostEqual(sum(caller_given), 1883.69, places=2)

    def test_fresh_assembly_total_matches_oracle(self):
        import json
        import beats_server
        hub = beats_server.DD_HUB_ROOT
        # Clip list: the episode plan, NEVER the shared root copy. The
        # root plan.json is the currently-loaded Cutroom project's working
        # copy and flips to 250's 14-clip plan whenever the user works on
        # 250 -- reading it here caused false 14 != 21 failures. The
        # code-only mirror clone has no plan files by design, so fall back
        # to the canonical hub plan (same 21 clip dicts with mosaic_run_id).
        clips = None
        local_ep_plan = DDMA_DIR / "projects" / ("episode_" + self.EP) / "plan.json"
        if local_ep_plan.exists():
            clips = json.loads(local_ep_plan.read_text(encoding="utf-8"))
        elif hub is not None:
            hub_plan = Path(str(hub)) / "episodes" / self.EP / "plan.json"
            if hub_plan.exists():
                clips = json.loads(hub_plan.read_text(encoding="utf-8"))
        if clips is None:
            self.skipTest("no clip plan available "
                          "(local episode plan and hub plan both absent)")
        self.assertEqual(len(clips), 21)
        run_paths = [H2.resolve_clip_run_path(self.EP, c, hub)
                     for c in clips]
        if hub is None or not Path(str(hub)).exists() or any(
                p is None or not p.exists() for p in run_paths):
            self.skipTest(f"hub run files unavailable (hub={hub})")
        total, sources = 0.0, []
        for c in clips:
            dur, src = H2.clip_composite_duration_explained(
                c, self.EP, hub)
            total += dur
            sources.append(src)
        self.assertTrue(all(s == "run-file-probe" for s in sources),
                        f"fresh assembly must probe run files: {sources}")
        self.assertLessEqual(abs(total - self.ORACLE_TOTAL),
                             self.TOLERANCE_S,
                             f"assembler total {total:.3f}s vs oracle "
                             f"{self.ORACLE_TOTAL:.3f}s")


class TestIssue143ManimPanelLanding(unittest.TestCase):
    """Pin the Issue 143 panel-landing path for completed H2 Manim designs.

    Proves:
    (1) Partial-coverage episodes (e.g. 250 with 4/14 mosaic_run_ids) still
        report has_beats=True when a clip's H2 Manim artifact exists, and
        _lf_cache_key invalidates when a Manim artifact or storyboard changes.
    (2) renderClipManimPanel lands a completed 250-1 design (kind ANCHOR,
        label ULTIMATE ANCHOR, hook Clip one, the ultimate anchor., stages
        list, playable video, Patch enabled) even when chInfo.has_beats was
        initially stale/false, and survives a page reload.
    """
    def test_partial_coverage_episode_reports_h2_manim_has_beats(self):
        import tempfile
        import archetype_studio as AS
        with tempfile.TemporaryDirectory() as td:
            old_script_dir = AS.SCRIPT_DIR
            old_resolve = AS._resolve_dd_hub_root
            try:
                AS.SCRIPT_DIR = td
                # Isolate the hub too: the fixture project must control every
                # artifact input (Issue 175 added the hub manims/ slot, and
                # the dev machine's real hub holds renders for these clips).
                AS._resolve_dd_hub_root = lambda: None
                AS._LF_INTERVALS_CACHE.clear()
                proj_dir = Path(td) / "projects" / "episode_250"
                proj_dir.mkdir(parents=True, exist_ok=True)
                clips_dir = Path(td) / "clips"
                clips_dir.mkdir(parents=True, exist_ok=True)
                # Episode 250 shape: clip 1 has mosaic_run_id + infographic_ready,
                # clip 4 has no mosaic_run_id (so h2_covered is False).
                plan = [
                    {"num": 1, "title": "Ultimate Anchor", "start": 0.0,
                     "end": 134.65, "duration": 134.65,
                     "mosaic_run_id": "4dc08028-5f8a-4d51-97e2-490e4cadc68d",
                     "infographic_ready": True},
                    {"num": 4, "title": "Part 4", "start": 134.65,
                     "end": 250.0, "duration": 115.35,
                     "mosaic_run_id": None},
                ]
                (proj_dir / "plan.json").write_text(
                    __import__("json").dumps(plan), encoding="utf-8")
                idx_before = AS.get_longform_timeline_index("250")
                ch1_before = next(
                    c for c in idx_before["chapters"] if c["clip_num"] == 1)
                self.assertFalse(ch1_before["has_beats"])
                key_before = AS._lf_cache_key("250")
                # Now the Manim render completes and writes 250-1-infographic.mp4
                (clips_dir / "250-1-infographic.mp4").write_bytes(b"mp4bytes")
                key_after = AS._lf_cache_key("250")
                self.assertNotEqual(key_before, key_after)
                idx_after = AS.get_longform_timeline_index("250")
                ch1_after = next(
                    c for c in idx_after["chapters"] if c["clip_num"] == 1)
                self.assertTrue(ch1_after["has_beats"])
            finally:
                AS.SCRIPT_DIR = old_script_dir
                AS._resolve_dd_hub_root = old_resolve
                AS._LF_INTERVALS_CACHE.clear()

    def test_panel_lands_completed_250_1_design_in_node_harness(self):
        import json
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        beats_html = (DDMA_DIR / "beats.html").read_text(encoding="utf-8")
        sb_path = (DDMA_DIR / "projects" / "episode_250" / "storyboards"
                   / "clip_1_storyboard.json")
        if sb_path.exists():
            sb_data = json.loads(sb_path.read_text(encoding="utf-8"))
        else:
            sb_data = {
                "clip_num": 1, "clip_title": "Ultimate Anchor",
                "total_duration": 134.65,
                "design": {
                    "kind": "anchor", "title": "Ultimate Anchor",
                    "anchor": {"label": "ULTIMATE ANCHOR",
                               "hook": "Clip one, the ultimate anchor."},
                    "directive": "Rule: one artifact — title first, plus this one anchor.",
                    "directive_report": "directive-honored: forced anchor",
                },
                "stages": [
                    {"start": 0.0, "end": 3.0, "kind": "title",
                     "title": "Ultimate Anchor", "text": "Ultimate Anchor"},
                    {"start": 3.0, "end": 28.82, "kind": "anchor",
                     "title": "Ultimate Anchor", "text": "Is infinity a boundless horizon or a terminal wall?"},
                    {"start": 28.82, "end": 58.89, "kind": "anchor",
                     "title": "Ultimate Anchor", "text": "So to map that kind of physical universe, we need a mathematical system."},
                    {"start": 58.89, "end": 93.09, "kind": "anchor",
                     "title": "Ultimate Anchor", "text": "The absolute essence of a division algebra is that it's this pristine space."},
                    {"start": 93.09, "end": 122.76, "kind": "anchor",
                     "title": "Ultimate Anchor", "text": "I want to make sure we are visualizing this correctly."},
                    {"start": 122.76, "end": 134.65, "kind": "anchor",
                     "title": "Ultimate Anchor", "text": "It scales logically. But what happens if the algebra isn't a division algebra?"},
                ],
            }
        # Extract escapeHtml and renderClipManimPanel from beats.html
        js_harness = f"""
const sbPayload = {json.dumps(sb_data)};
const htmlSrc = {json.dumps(beats_html)};
function extractFn(src, name) {{
    const marker = name.startsWith('async ') ? name : ('function ' + name);
    const start = src.indexOf(marker);
    if (start < 0) throw new Error('missing ' + name);
    let depth = 0, i = src.indexOf('{{', start);
    for (; i < src.length; i++) {{
        if (src[i] === '{{') depth++;
        else if (src[i] === '}}') {{
            depth--;
            if (depth === 0) return src.slice(start, i + 1);
        }}
    }}
    throw new Error('unclosed ' + name);
}}
const escapeFn = extractFn(htmlSrc, 'escapeHtml');
const panelFn = extractFn(htmlSrc, 'async function renderClipManimPanel');
const container = {{ innerHTML: '' }};
const document = {{
    getElementById: (id) => (id === 'beats-below-player' ? container : null)
}};
const lfTimelineIndex = {{ has_video: false }};
function beatsEpisode() {{ return '250'; }}
async function fetch(url) {{
    return {{
        ok: true, status: 200,
        json: async () => ({{
            success: true, ep: '250', clip_num: 1,
            storyboard: sbPayload,
            manim_artifact_mtime: 1764295000.0,
            master_mtime: null
        }})
    }};
}}
eval(escapeFn);
eval(panelFn);
(async () => {{
    const chInfo = {{ clip_num: 1, title: 'Ultimate Anchor', has_beats: false }};
    await renderClipManimPanel(1, chInfo);
    console.log(JSON.stringify({{
        html: container.innerHTML,
        has_beats_after: chInfo.has_beats
    }}));
}})();
"""
        proc = subprocess.run([node, "-e", js_harness],
                              capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip())
        html = out["html"]
        self.assertTrue(out["has_beats_after"])
        self.assertNotIn("No Manim yet", html)
        self.assertIn("Manim ready - 6 stages, 134.65s - 250-1-manim.mp4", html)
        self.assertIn("Anchor: ULTIMATE ANCHOR - Clip one, the ultimate anchor.", html)
        self.assertIn("lf-manim-stages-list", html)
        self.assertIn("Stage 1 (", html)
        self.assertIn("lf-manim-infographic-video", html)
        self.assertIn("source=manim", html)
        self.assertNotIn("disabled>⚡ Patch", html)

    def test_manim_only_clip_media_ignores_hub_mosaic_short(self):
        import tempfile
        import beats_server as BS
        with tempfile.TemporaryDirectory() as td:
            old_hub = BS.DD_HUB_ROOT
            old_ddma = BS.DDMA_DIR
            try:
                hub_dir = Path(td) / "hub"
                ddma_dir = Path(td) / "ddma"
                hub_ep = hub_dir / "episodes" / "250"
                local_clips = ddma_dir / "clips"
                hub_ep.mkdir(parents=True, exist_ok=True)
                local_clips.mkdir(parents=True, exist_ok=True)
                BS.DD_HUB_ROOT = hub_dir
                BS.DDMA_DIR = ddma_dir
                # Hub holds the compiled Mosaic short (candidate 4 in find_clip_media)
                mosaic_short = hub_ep / "250-1.mp4"
                mosaic_short.write_bytes(b"mosaic-short-140s")
                # When no Manim files exist, Manim-only lookup returns None (404),
                # never falling back to the hub Mosaic short; general lookup returns mosaic_short.
                self.assertIsNone(BS.find_manim_clip_media("250", 1))
                self.assertEqual(BS.find_clip_media("250", 1), mosaic_short)
                # When local 250-1-manim.mp4 exists, Manim-only lookup returns it
                # instead of being shadowed by hub 250-1.mp4.
                local_manim = local_clips / "250-1-manim.mp4"
                local_infographic = local_clips / "250-1-infographic.mp4"
                local_infographic.write_bytes(b"manim-infographic-134s")
                self.assertEqual(BS.find_manim_clip_media("250", 1), local_infographic)
                local_manim.write_bytes(b"manim-compiled-134s")
                self.assertEqual(BS.find_manim_clip_media("250", 1), local_manim)
                # Top-player general lookup remains unchanged (hub 250-1.mp4 still candidate 4).
                self.assertEqual(BS.find_clip_media("250", 1), mosaic_short)
            finally:
                BS.DD_HUB_ROOT = old_hub
                BS.DDMA_DIR = old_ddma


class TestManimConfiguratorAndMosaicRemoval(unittest.TestCase):
    """Pin the Spec H2 Manim configurator (V1-V9) and Mosaic retrigger removal."""

    CATALOG = [
        {"section": "1. Octonionic Substrate",
         "text": "x = x_0 e_0 + sum x_i e_i",
         "norm": "x = x 0 e 0 + i = 1 sum 7 x i e i",
         "tex": r"x = x_0 e_0 + \sum_{i=1}^7 x_i e_i"},
        {"section": "1. Associator",
         "text": "[x, y, z] = (xy)z - x(yz) != 0",
         "norm": "[ x , y , z ] = ( x y ) z - x ( yz ) != 0",
         "tex": r"[x, y, z] \equiv (xy)z - x(yz) \neq 0"},
    ]
    TR = "Clip one, the ultimate anchor. Is infinity a boundless horizon or a terminal wall? That is the big question."

    def test_v2_kind_forces_anchor_formula_diagram(self):
        import manim_fresh_design as F
        # Kind=ANCHOR + label
        art_a, rep_a = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 90.0, self.CATALOG,
            genai_mod=None, clip_num=1, kind="anchor",
            anchor_label="BOUNDLESS HORIZON",
            anchor_hook="Is infinity a boundless horizon?")
        da = art_a["design"]
        self.assertEqual(da["kind"], "anchor")
        self.assertEqual(da["anchor"]["label"], "BOUNDLESS HORIZON")
        self.assertEqual(da["anchor"]["hook"], "Is infinity a boundless horizon?")
        self.assertIn("kind-forced: anchor", da["directive_report"])
        self.assertTrue(any("kind-forced: anchor" in r for r in rep_a))

        # Kind=FORMULA + catalog index
        art_f, rep_f = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 90.0, self.CATALOG,
            genai_mod=None, clip_num=1, kind="formula", equation_ref=1)
        df = art_f["design"]
        self.assertEqual(df["kind"], "formula")
        self.assertEqual(df["equation_ref"], 1)
        self.assertEqual(df["equation_norm"], self.CATALOG[1]["norm"])
        self.assertIn("kind-forced: formula", df["directive_report"])
        self.assertIn("equation-picked: catalog 1", df["directive_report"])

        # Kind=DIAGRAM + tunnel
        art_d, rep_d = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 90.0, self.CATALOG,
            genai_mod=None, clip_num=1, kind="diagram", diagram="tunnel")
        dd = art_d["design"]
        self.assertEqual(dd["kind"], "diagram")
        self.assertEqual(dd["diagram"], "tunnel")
        self.assertIn("kind-forced: diagram", dd["directive_report"])
        self.assertIn("diagram-picked: tunnel", dd["directive_report"])

    def test_v3_guard_out_of_range_equation_ref_degrades_to_anchor(self):
        import manim_fresh_design as F
        art, rep = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 90.0, self.CATALOG,
            genai_mod=None, clip_num=1, kind="formula", equation_ref=99)
        d = art["design"]
        self.assertEqual(d["kind"], "anchor")
        self.assertIsNone(d["equation_norm"])
        self.assertIn("equation-rejected-not-on-page", d["directive_report"])
        self.assertTrue(any("equation-rejected-not-on-page" in r for r in rep))

    def test_v4_prompt_override_records_fallback_deterministic_and_gemini(self):
        import json
        import manim_fresh_design as F
        # With Gemini unavailable (None / 401), deterministic fallback runs from structured params
        art_fb, rep_fb = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 90.0, self.CATALOG,
            genai_mod=None, clip_num=1, kind="diagram", diagram="numberline",
            prompt_override="Custom edited prompt text")
        dfb = art_fb["design"]
        self.assertEqual(dfb["kind"], "diagram")
        self.assertEqual(dfb["diagram"], "numberline")
        self.assertEqual(dfb["prompt_override"], "Custom edited prompt text")
        self.assertIn("prompt-override: fallback-deterministic", dfb["directive_report"])
        self.assertTrue(any("prompt-override: fallback-deterministic" in r for r in rep_fb))

        # With Gemini available, prompt_override is passed verbatim and reported as prompt-override: gemini
        seen_prompts = []
        class _FakeModel:
            def generate_content(self, p):
                seen_prompts.append(p)
                class _R:
                    text = json.dumps({"kind": "diagram", "diagram": "groundzero",
                                       "equation_ref": None, "equation_display": "",
                                       "anchor_label": None, "reason": "gemini override"})
                return _R()
        class _FakeGen:
            def GenerativeModel(self, name):
                return _FakeModel()

        art_g, rep_g = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 90.0, self.CATALOG,
            genai_mod=_FakeGen(), clip_num=1,
            prompt_override="VERBATIM OVERRIDE PROMPT")
        dg = art_g["design"]
        self.assertEqual(seen_prompts[0], "VERBATIM OVERRIDE PROMPT")
        self.assertEqual(dg["kind"], "diagram")
        self.assertEqual(dg["diagram"], "groundzero")
        self.assertIn("prompt-override: gemini", dg["directive_report"])

    def test_v5_rerender_unchanged_storyboard_vs_changed_override(self):
        import json
        import manim_fresh_design as F
        art, _ = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 90.0, self.CATALOG,
            genai_mod=None, clip_num=1, kind="anchor",
            anchor_label="ULTIMATE ANCHOR",
            anchor_hook="Clip one, the ultimate anchor.")
        sb = {
            "clip_num": 1, "clip_title": "Ultimate Anchor",
            "total_duration": 90.0,
            "design": art["design"],
            "scenes": art["stages"],
            "stages": art["stages"],
        }
        orig_bytes = json.dumps(sb, sort_keys=True)
        # Re-render with identical configurator values: pure redraw, changed=False, bytes identical
        sb_same, changed_same = F.apply_configurator_overrides_to_storyboard(
            sb, self.TR, "Ultimate Anchor", 90.0, self.CATALOG,
            clip_num=1, kind="anchor", anchor_label="ULTIMATE ANCHOR",
            anchor_hook="Clip one, the ultimate anchor.")
        self.assertFalse(changed_same)
        self.assertEqual(json.dumps(sb_same, sort_keys=True), orig_bytes)

        # Re-render with modified Kind (FORMULA + catalog 0): updates storyboard deterministically
        sb_mod, changed_mod = F.apply_configurator_overrides_to_storyboard(
            sb, self.TR, "Ultimate Anchor", 90.0, self.CATALOG,
            clip_num=1, kind="formula", equation_ref=0, ep_num="249")
        self.assertTrue(changed_mod)
        self.assertEqual(sb_mod["design"]["kind"], "formula")
        self.assertEqual(sb_mod["design"]["equation_ref"], 0)
        self.assertEqual(sb_mod["design"]["equation_tex"], self.CATALOG[0]["tex"])

    def test_v6_mosaic_and_manim_retrigger_removed_from_page_and_refused_by_server(self):
        import io
        import json
        import beats_server as BS
        beats_html = (DDMA_DIR / "beats.html").read_text(encoding="utf-8")
        self.assertNotIn("btn-retrigger-mosaic", beats_html)
        self.assertNotIn("Retrigger Mosaic-only", beats_html)
        self.assertNotIn("beatsMosaicRetrigger", beats_html)
        # Spec H2 XXXI (Issue 166): the top-row Retrigger Manim-only button
        # is gone too (its endpoint went with it); the right-panel Re-render
        # path (design_artifacts) is untouched.
        self.assertNotIn("btn-retrigger-manim", beats_html)
        self.assertNotIn("Retrigger Manim-only", beats_html)
        self.assertNotIn("compositeRetrigger", beats_html)
        self.assertNotIn("switchClipToManim", beats_html)
        self.assertNotIn("/api/beats/composite_retrigger", beats_html)

        # Exercise BeatsHandler POST /api/beats/mosaic_retry: must refuse with
        # HTTP 400 and "Mosaic runs happen in Cutroom" without touching the
        # curator. (The /api/beats/composite_retrigger endpoint was removed in
        # Spec H2 XXXI alongside its only caller, the top-row button.)
        for path, payload in (
            ("/api/beats/mosaic_retry", {"ep": "249", "clip_num": 1}),
        ):
            raw_body = json.dumps(payload).encode("utf-8")
            sent = {}
            handler = BS.BeatsHandler.__new__(BS.BeatsHandler)
            handler.path = path
            handler.headers = {"Content-Length": str(len(raw_body))}
            handler.rfile = io.BytesIO(raw_body)
            handler.send_json = lambda data, status=200, _s=sent: _s.update({"status": status, "data": data})
            handler.do_POST()
            self.assertEqual(sent.get("status"), 400)
            self.assertFalse(sent["data"].get("success", True))
            self.assertIn("Mosaic runs happen in Cutroom", sent["data"].get("error", ""))

    def test_v1_v9_configurator_dom_prefill_reset_and_clip_switch(self):
        import json
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        beats_html = (DDMA_DIR / "beats.html").read_text(encoding="utf-8")
        js_harness = f"""
const htmlSrc = {json.dumps(beats_html)};
function extractFn(src, name) {{
    const marker = name.includes('function ') ? name : ('function ' + name);
    const start = src.indexOf(marker);
    if (start < 0) throw new Error('missing ' + name);
    let depth = 0, i = src.indexOf('{{', start);
    for (; i < src.length; i++) {{
        if (src[i] === '{{') depth++;
        else if (src[i] === '}}') {{
            depth--;
            if (depth === 0) return src.slice(start, i + 1);
        }}
    }}
    throw new Error('unclosed ' + name);
}}
let lfConfigState = null;
let lfActiveClipNum = 3;
const elements = {{}};
function getEl(id) {{
    if (!elements[id]) elements[id] = {{ id, innerHTML: '', innerText: '', value: '', style: {{}} }};
    return elements[id];
}}
const document = {{ getElementById: getEl }};
const katex = {{ renderToString: (t) => '<span class="katex">' + t + '</span>' }};
function beatsEpisode() {{ return '249'; }}
const clipPayloads = {{
    3: {{
        success: true, ep: '249', clip_num: 3,
        title: 'Division Algebras', transcript: 'Clip three, division algebras.',
        body_duration: 87.17, hook: 'Clip three, division algebras.',
        catalog: [
            {{ section: '1. Octonions', norm: 'x = x0 e0', tex: 'x = x_0 e_0' }},
            {{ section: '1. Associator', norm: '[x,y,z] != 0', tex: '[x,y,z] \\\\neq 0' }}
        ],
        prior_equations: {{}},
        has_storyboard: true,
        stored_design: {{
            kind: 'formula', equation_norm: '[x,y,z] != 0',
            directive: 'use the associator equation',
            directive_report: 'directive-honored: equation 1',
            prompt_override: 'STORED OVERRIDE CLIP 3'
        }},
        defaults: {{
            kind: 'formula', equation_ref: 1, diagram: 'numberline',
            anchor_label: 'DIVISION ALGEBRAS', anchor_hook: 'Clip three, division algebras.',
            directive: 'use the associator equation', prompt_override: 'STORED OVERRIDE CLIP 3'
        }},
        composed_prompt: 'COMPOSED DEFAULT CLIP 3'
    }},
    1: {{
        success: true, ep: '250', clip_num: 1,
        title: 'Ultimate Anchor', transcript: 'Clip one, the ultimate anchor.',
        body_duration: 134.65, hook: 'Clip one, the ultimate anchor.',
        catalog: [{{ section: '2.1 Cancellation Law', norm: 'a(x-y)=0', tex: 'a(x-y)=0' }}],
        prior_equations: {{}},
        has_storyboard: false,
        stored_design: null,
        defaults: {{
            kind: 'anchor', equation_ref: 0, diagram: 'numberline',
            anchor_label: 'ULTIMATE ANCHOR', anchor_hook: 'Clip one, the ultimate anchor.',
            directive: '', prompt_override: ''
        }},
        composed_prompt: 'COMPOSED DEFAULT CLIP 1'
    }}
}};
async function fetch(url) {{
    const m = url.match(/clip_num=(\\d+)/);
    const c = m ? Number(m[1]) : 3;
    return {{ ok: true, status: 200, json: async () => clipPayloads[c] }};
}}
for (const fn of [
    'escapeHtml', 'renderKatexMathHtml', 'composeClientEffectivePrompt',
    'elementsMapHasValue', 'syncConfiguratorFromDom',
    'updateConfiguratorPromptIfClean',
    'onConfiguratorKindChange', 'toggleEquationDropdown', 'selectCatalogEquation',
    'onConfiguratorPromptInput', 'resetConfiguratorPrompt', 'renderConfiguratorSlot',
    'async function renderManimConfigurator', 'collectConfiguratorPayload'
]) {{
    eval(extractFn(htmlSrc, fn));
}}
(async () => {{
    // 1. Load clip 3 (stored FORMULA design with prompt override)
    await renderManimConfigurator(3, {{ design: clipPayloads[3].stored_design }}, 'Last outcome: directive-honored: equation 1');
    const html3 = getEl('lf-manim-configurator').innerHTML;
    const slot3 = getEl('lf-cfg-slot-container').innerHTML;
    const state3 = Object.assign({{}}, lfConfigState);
    // Simulate unsubmitted typing on clip 3
    getEl('lf-manim-directive').value = 'UNSUBMITTED TYPING';
    getEl('lf-cfg-effective-prompt').value = 'UNSUBMITTED PROMPT EDIT';
    onConfiguratorPromptInput();
    // Reset prompt on clip 3 restores composed default
    resetConfiguratorPrompt();
    const afterResetPrompt = getEl('lf-cfg-effective-prompt').value;
    // 2. Switch to clip 1 (no stored storyboard): unsubmitted typing must not carry over, Re-render disabled
    getEl('lf-manim-directive').value = 'UNSUBMITTED TYPING';
    await renderManimConfigurator(1, null, '');
    const html1 = getEl('lf-manim-configurator').innerHTML;
    const slot1 = getEl('lf-cfg-slot-container').innerHTML;
    const state1 = Object.assign({{}}, lfConfigState);
    console.log(JSON.stringify({{
        html3, slot3, state3, afterResetPrompt, html1, slot1, state1
    }}));
}})();
"""
        proc = subprocess.run([node, "-e", js_harness],
                              capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout.strip())
        # V1: clip 3 prefilled with formula, catalog equation 1, directive, stored prompt override, Re-render enabled
        self.assertEqual(res["state3"]["kind"], "formula")
        self.assertEqual(res["state3"]["equation_ref"], 1)
        self.assertIn("STORED OVERRIDE CLIP 3", res["html3"])
        self.assertIn("katex", res["slot3"])
        self.assertIn("1. Associator", res["slot3"])
        self.assertNotIn("disabled>Re-render", res["html3"])
        # V4: Reset to default restores composed prompt
        self.assertIn("You design ONE sustained Manim artifact", res["afterResetPrompt"])
        # V9: Switching to clip 1 drops unsubmitted typing, prefills clip 1 anchor defaults, disables Re-render (no stored design)
        self.assertEqual(res["state1"]["kind"], "anchor")
        self.assertEqual(res["state1"]["directive"], "")
        self.assertNotIn("UNSUBMITTED TYPING", res["html1"])
        self.assertIn("ULTIMATE ANCHOR", res["slot1"])
        self.assertIn("disabled>Re-render", res["html1"])

    def test_manim_panel_video_refresh_diagram_codegen_and_lookup_freshness(self):
        import os
        import tempfile
        import time
        import beats_server as BS
        import manim_fresh_design as F
        # 1. Verify groundzero and tunnel diagram stages emit valid integer-indexed
        # list comprehensions (rings[i], sqs[i]) — never set-indexed rings[{i}] / sqs[{i}] —
        # and honour _render_archetype="DIAGRAM" + _render_ep="250" on Stage 1 (title) and Stages 2..6 (diagram).
        art_gz, _ = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 134.65, self.CATALOG,
            genai_mod=None, clip_num=1, kind="diagram", diagram="groundzero")
        self.assertEqual(art_gz["design"]["kind"], "diagram")
        self.assertEqual(art_gz["design"]["diagram"], "groundzero")
        for idx, st in enumerate(art_gz["stages"], start=1):
            st_copy = dict(st)
            st_copy["_render_archetype"] = "DIAGRAM"
            st_copy["_render_title"] = "Ultimate Anchor"
            st_copy["_render_ep"] = "250"
            code = F.render_stage_manim_code(st_copy, f"PedagogicalScene{idx}", 20.0)
            self.assertNotIn("rings[{i}]", code)
            self.assertNotIn("sqs[{i}]", code)
            self.assertIn('"DIAGRAM"', code)
            self.assertIn('"deepDive podcast \\u00b7 Ep 250"' if "\\u00b7" in code else "deepDive podcast · Ep 250", code)
            if st["kind"] == "diagram":
                self.assertIn("rings[i]", code)

        # 2. Reversibility: re-designing with directive="anchor" switches design and footer archetype back to ANCHOR.
        art_an, _ = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 134.65, self.CATALOG,
            genai_mod=None, clip_num=1, directive="anchor", kind="diagram", diagram="groundzero")
        self.assertEqual(art_an["design"]["kind"], "anchor")
        for idx, st in enumerate(art_an["stages"], start=1):
            st_copy = dict(st)
            st_copy["_render_archetype"] = "ANCHOR"
            st_copy["_render_title"] = "Ultimate Anchor"
            st_copy["_render_ep"] = "250"
            code = F.render_stage_manim_code(st_copy, f"PedagogicalScene{idx}", 20.0)
            self.assertIn('"ANCHOR"', code)

        # 3. Verify find_manim_clip_media prefers fresher local clips over stale hub files
        # and prefers the newest mtime between -manim.mp4 and -infographic.mp4.
        with tempfile.TemporaryDirectory() as td:
            old_hub = BS.DD_HUB_ROOT
            old_ddma = BS.DDMA_DIR
            try:
                hub_dir = Path(td) / "hub"
                ddma_dir = Path(td) / "ddma"
                hub_ep = hub_dir / "episodes" / "250"
                local_clips = ddma_dir / "clips"
                hub_ep.mkdir(parents=True, exist_ok=True)
                local_clips.mkdir(parents=True, exist_ok=True)
                BS.DD_HUB_ROOT = hub_dir
                BS.DDMA_DIR = ddma_dir
                stale_hub_manim = hub_ep / "250-1-manim.mp4"
                stale_hub_manim.write_bytes(b"stale-hub-anchor")
                local_infographic = local_clips / "250-1-infographic.mp4"
                local_manim = local_clips / "250-1-manim.mp4"
                local_manim.write_bytes(b"older-local-manim")
                now = time.time()
                os.utime(local_manim, (now - 30, now - 30))
                local_infographic.write_bytes(b"newer-local-infographic")
                os.utime(local_infographic, (now - 5, now - 5))
                # While compile-clip has not yet updated -manim.mp4, newer -infographic.mp4 wins
                self.assertEqual(BS.find_manim_clip_media("250", 1), local_infographic)
                # Once compile-clip finishes writing -manim.mp4 with latest mtime, -manim.mp4 wins
                local_manim.write_bytes(b"freshest-local-manim-diagram")
                os.utime(local_manim, (now, now))
                self.assertEqual(BS.find_manim_clip_media("250", 1), local_manim)
            finally:
                BS.DD_HUB_ROOT = old_hub
                BS.DDMA_DIR = old_ddma

    def test_v1_v4_diagram_text_overlap_and_editable_override(self):
        import manim_fresh_design as F
        # V1: Diagram text & visual geometry separation across all stages (no overlap)
        art_default, rep_default = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 134.65, self.CATALOG,
            genai_mod=None, clip_num=1, kind="diagram", diagram="groundzero")
        self.assertEqual(art_default["design"]["kind"], "diagram")
        self.assertEqual(art_default["design"]["diagram"], "groundzero")
        self.assertIsNone(art_default["design"].get("diagram_text"))
        self.assertIn("diagram-text: transcript", art_default["design"]["directive_report"])
        for idx, st in enumerate(art_default["stages"], start=1):
            st_copy = dict(st)
            st_copy["_render_archetype"] = "DIAGRAM"
            st_copy["_render_title"] = "Ultimate Anchor"
            st_copy["_render_ep"] = "250"
            code = F.render_stage_manim_code(st_copy, f"PedagogicalScene{idx}", 20.0)
            self.assertIn('"DIAGRAM"', code)
            if st["kind"] == "diagram":
                # Spec H2 XXIX (Issue 163): spoken stage sentences (_sent) are omitted from the 740x740 infographic;
                # only the Ground zero rings + core dot and bottom footer chrome are rendered.
                self.assertNotIn("_sent", code)
                self.assertIn("gz = VGroup(*rings).move_to([0, 0.0, 0])", code)
                self.assertIn("core = Dot(color=\"#FFFFFF\").scale(1.4).move_to([0, 0.0, 0])", code)

        # V2: Short custom diagram_text override replaces stage text on every diagram stage in storyboard
        short_txt = "Zero divisors halt infinite growth."
        art_short, rep_short = F.design_clip_artifact(
            self.TR, "Ultimate Anchor", 134.65, self.CATALOG,
            genai_mod=None, clip_num=1, kind="diagram", diagram="groundzero",
            diagram_text=short_txt)
        self.assertEqual(art_short["design"]["diagram_text"], short_txt)
        self.assertIn("diagram-text: override", art_short["design"]["directive_report"])
        self.assertTrue(any("diagram-text: override" in r for r in rep_short))
        for idx, st in enumerate(art_short["stages"], start=1):
            if st["kind"] == "diagram":
                self.assertEqual(st["text"], short_txt)
                code = F.render_stage_manim_code(st, f"PedagogicalScene{idx}", 20.0)
                self.assertNotIn("_sent", code)
                self.assertNotIn("boundless horizon", code)

        # V3: Totally different diagram_text (unrelated to transcript) proves free-text override in storyboard
        custom_unrelated = "FANO PLANE OCTONION MULTIPLICATION TRIAD"
        sb_initial = {
            "clip_num": 1, "clip_title": "Ultimate Anchor",
            "total_duration": 134.65,
            "design": art_short["design"],
            "scenes": art_short["stages"],
            "stages": art_short["stages"],
        }
        sb_custom, changed_custom = F.apply_configurator_overrides_to_storyboard(
            sb_initial, self.TR, "Ultimate Anchor", 134.65, self.CATALOG,
            clip_num=1, kind="diagram", diagram="groundzero",
            diagram_text=custom_unrelated, ep_num="250")
        self.assertTrue(changed_custom)
        self.assertEqual(sb_custom["design"]["diagram_text"], custom_unrelated)
        self.assertIn("diagram-text: override", sb_custom["design"]["directive_report"])
        for idx, st in enumerate(sb_custom["stages"], start=1):
            if st["kind"] == "diagram":
                self.assertEqual(st["text"], custom_unrelated)
                code = F.render_stage_manim_code(st, f"PedagogicalScene{idx}", 20.0)
                self.assertNotIn("_sent", code)

        # V4: Empty diagram_text falls back to transcript stage text
        sb_fallback, changed_fb = F.apply_configurator_overrides_to_storyboard(
            sb_custom, self.TR, "Ultimate Anchor", 134.65, self.CATALOG,
            clip_num=1, kind="diagram", diagram="groundzero",
            diagram_text="", ep_num="250")
        self.assertTrue(changed_fb)
        self.assertIsNone(sb_fallback["design"].get("diagram_text"))
        self.assertIn("diagram-text: transcript", sb_fallback["design"]["directive_report"])
        diag_texts = [st["text"] for st in sb_fallback["stages"] if st["kind"] == "diagram"]
        self.assertEqual(diag_texts, [
            "Is infinity a boundless horizon or a terminal wall?",
            "That is the big question.",
        ])

    def test_v5_v8_squishiness_progress_and_prompt_integrity(self):
        import json
        import shutil
        import subprocess
        import tempfile
        import manim_fresh_design as F

        # V8: Episode 250 Clip 1 full transcript (42 sentences) + equation catalog integrity
        plan_250_path = DDMA_DIR / "projects" / "episode_250" / "plan.json"
        if plan_250_path.exists():
            plan_250 = json.loads(plan_250_path.read_text(encoding="utf-8"))
            clip1 = next(c for c in plan_250 if c.get("num") == 1)
            tr_250_1 = " ".join(ch.get("text", "") for ch in (clip1.get("caption_chunks") or [])).strip()
        else:
            tr_250_1 = " ".join([
                "Clip one, the ultimate anchor.",
                "Is infinity a boundless horizon or a terminal wall?",
                "That is the big question, really.",
                "Okay.",
                "Let's unpack this.",
                "When we look at the physical universe or, you know, when we look at quantum mechanics or even just the basic laws of thermodynamics.",
                "The things we deal with every day.",
                "Right.",
                "We inherently trust that cause and effect exist.",
                "We trust that reality doesn't just glitch out and delete things for no reason.",
                "So to map that kind of physical universe, we need a mathematical system that is entirely foolproof.",
                "Absolutely foolproof.",
                "Right.",
                "We need a system with unbreakable structural integrity.",
                "But what does that actually mean mathematically?",
                "Like, how do we define a system that we can trust with the weight of the universe?",
                "Well, when mathematicians talk about a truly foolproof system, they are talking about what is formally called a division algebra.",
                "A division algebra.",
                "Yeah.",
                "The absolute essence of a division algebra is that it's this pristine, continuous mathematical space.",
                "It is an algebraic environment that is completely and utterly free of structural traps.",
                "Free of traps.",
                "Right.",
                "Okay.",
                "Think of it as a logical ecosystem that allows for continuous deterministic transformations without the sudden, inexplicable annihilation of data.",
                "That sounds intense.",
                "It is.",
                "It is a system where the rules of arithmetic behave exactly as you intuitively expect them to, no matter how large or small the numbers become.",
                "I want to make sure we are visualizing this correctly rather than relying on, like, abstract terms.",
                "In our previous notes, we used this idea of a flawless, infinitely stretching highway.",
                "Yes, I really like that metaphor.",
                "Right.",
                "It is perfectly smooth tarmac.",
                "You can drive your vehicle forward forever, scaling up your distance continuously.",
                "A division algebra is that flawless highway.",
                "Every single mile you drive maps perfectly to a mile on the odometer.",
                "Exactly.",
                "It scales logically.",
                "But what happens if the algebra isn't a division algebra?",
                "Imagine if suddenly, right in the middle of that pristine road, there is a pothole.",
                "But a very specific kind of pothole.",
                "Right.",
            ])
        sents_250_1 = F.split_sentences(tr_250_1)
        self.assertEqual(len(sents_250_1), 42)

        with tempfile.TemporaryDirectory() as td:
            cat_250 = F.fetch_episode_equations("250", cache_path=f"{td}/ep250.json", refresh=True)
            self.assertGreaterEqual(len(cat_250), 7)
            # [0] and [5] have complete right-hand sides ("= 0"), never truncated at "="
            self.assertEqual(cat_250[0]["norm"], "a ( x − y ) = 0")
            self.assertEqual(cat_250[5]["norm"], "a ⋅ b = 0")
            # [3] and [4] have complete subscripts and denominator ("e_1 + e_10", "e_4 − e_15", "/ √2")
            self.assertIn("e_1 + e_10", cat_250[3]["norm"])
            self.assertIn("√2", cat_250[3]["norm"])
            self.assertIn("e_4 − e_15", cat_250[4]["norm"])
            self.assertIn("√2", cat_250[4]["norm"])
            for entry in cat_250:
                self.assertFalse(F._is_broken_equation_norm(entry["norm"]), entry["norm"])

            # Verify effective prompt integrity across DIAGRAM, FORMULA, and ANCHOR
            for kind_name, extra in (
                ("diagram", {"diagram": "groundzero", "diagram_text": "Custom groundzero caption"}),
                ("formula", {"equation_ref": 0}),
                ("anchor", {"anchor_label": "ULTIMATE ANCHOR", "anchor_hook": sents_250_1[0]}),
            ):
                p = F.compose_design_prompt(
                    tr_250_1, "Ultimate Anchor", 134.65, cat_250,
                    kind=kind_name, **extra)
                # All 42 sentences listed (including the last sentence)
                self.assertIn("Sentences (42):", p)
                self.assertIn("pothole", p)
                # No broken catalog entries
                self.assertIn("[0] (2.1 The Cancellation Law and Integral Domains) a ( x − y ) = 0", p)
                self.assertIn("[5] (6.1 Explicit Anatomy of a Zero Divisor in 16D) a ⋅ b = 0", p)
                # Structured design parameters and Design mode appear BEFORE "Return ONLY a JSON object"
                idx_struct = p.index("Structured design parameters:")
                idx_mode = p.index("Design mode:")
                idx_json = p.index("Return ONLY a JSON object, no other text:")
                self.assertLess(idx_struct, idx_json)
                self.assertLess(idx_mode, idx_json)
                # Prompt ends cleanly with the JSON template closing brace
                self.assertTrue(p.strip().endswith('"}'))

        # V5: Verify Beats Studio layout widths, non-truncated clip titles, tall/resizable prompt box,
        # Diagram text field in configurator, and live Re-render progress indicator in Node harness
        beats_html = (DDMA_DIR / "beats.html").read_text(encoding="utf-8")
        self.assertIn("grid-template-columns: 320px minmax(0, 1fr) 440px", beats_html)
        self.assertNotIn("ch.title.slice(0, 18)", beats_html)
        self.assertIn('rows="16"', beats_html)
        self.assertIn("min-height:280px;resize:vertical", beats_html)
        self.assertIn("btn-expand-effective-prompt", beats_html)
        self.assertIn("lf-cfg-diagram-text", beats_html)

        node = shutil.which("node")
        if not node:
            self.skipTest("node not available")
        js_harness = f"""
const htmlSrc = {json.dumps(beats_html)};
function extractFn(src, name) {{
    const marker = name.includes('function ') ? name : ('function ' + name);
    const start = src.indexOf(marker);
    if (start < 0) throw new Error('missing ' + name);
    let depth = 0, i = src.indexOf('{{', start);
    for (; i < src.length; i++) {{
        if (src[i] === '{{') depth++;
        else if (src[i] === '}}') {{
            depth--;
            if (depth === 0) return src.slice(start, i + 1);
        }}
    }}
    throw new Error('unclosed ' + name);
}}
let lfConfigState = null;
let lfActiveClipNum = 1;
let lfActiveJobsByClip = {{}};
const elements = {{}};
function getEl(id) {{
    if (!elements[id]) {{
        elements[id] = {{
            id, innerHTML: '', innerText: '', textContent: '', value: '',
            disabled: false, rows: 16, dataset: {{}},
            style: {{ setProperty(k, v) {{ this[k] = v; }}, removeProperty(k) {{ delete this[k]; }} }},
            classList: {{
                _s: new Set(),
                add(...c) {{ c.forEach(x => this._s.add(x)); }},
                remove(...c) {{ c.forEach(x => this._s.delete(x)); }},
                contains(x) {{ return this._s.has(x); }}
            }}
        }};
    }}
    return elements[id];
}}
const document = {{ getElementById: getEl }};
const katex = {{ renderToString: (t) => '<span class="katex">' + t + '</span>' }};
function beatsEpisode() {{ return '250'; }}
function normClipNum(v) {{ return Number(v); }}
async function fetch(url) {{
    return {{
        ok: true, status: 200,
        json: async () => ({{
            success: true, ep: '250', clip_num: 1,
            title: 'Ultimate Anchor',
            transcript: 'Clip one, the ultimate anchor. Is infinity a boundless horizon or a terminal wall?',
            body_duration: 134.65,
            hook: 'Is infinity a boundless horizon or a terminal wall?',
            default_diagram_text: 'Is infinity a boundless horizon or a terminal wall?',
            catalog: [{{ section: '2.1 Cancellation Law', norm: 'a ( x − y ) = 0', tex: 'a(x - y) = 0' }}],
            prior_equations: {{}},
            has_storyboard: true,
            stored_design: {{ kind: 'diagram', diagram: 'groundzero', diagram_text: 'Short custom diagram text' }},
            defaults: {{
                kind: 'diagram', equation_ref: 0, diagram: 'groundzero',
                diagram_text: 'Short custom diagram text',
                anchor_label: 'ULTIMATE ANCHOR', anchor_hook: 'Is infinity a boundless horizon or a terminal wall?',
                directive: '', prompt_override: ''
            }}
        }})
    }};
}}
for (const fn of [
    'escapeHtml', 'renderKatexMathHtml', 'composeClientEffectivePrompt',
    'elementsMapHasValue', 'syncConfiguratorFromDom', 'toggleEffectivePromptExpand',
    'updateConfiguratorPromptIfClean', 'onConfiguratorKindChange',
    'toggleEquationDropdown', 'selectCatalogEquation',
    'onConfiguratorPromptInput', 'resetConfiguratorPrompt',
    'renderConfiguratorSlot', 'setClipProgressState',
    'syncActiveClipButtonProgress', 'async function renderManimConfigurator',
    'collectConfiguratorPayload'
]) {{
    eval(extractFn(htmlSrc, fn));
}}
(async () => {{
    await renderManimConfigurator(1, {{ design: {{ kind: 'diagram', diagram: 'groundzero', diagram_text: 'Short custom diagram text' }} }}, '');
    const slotHtml = getEl('lf-cfg-slot-container').innerHTML;
    getEl('lf-cfg-diagram-text').value = 'Totally different user text';
    updateConfiguratorPromptIfClean();
    const payload = collectConfiguratorPayload();
    // Simulate Re-render in progress (45%, render scene 3/6)
    setClipProgressState(1, {{ status: 'running', progress: 45, stage: 'render scene 3/6' }});
    const btnDuring = getEl('btn-rerender-manim').innerHTML;
    const statusDuring = getEl('lf-rerender-progress-status').textContent;
    const hasProgressClass = getEl('btn-rerender-manim').classList.contains('btn-mosaic-progress');
    // Finish job
    setClipProgressState(1, {{ status: 'done', progress: 100, stage: 'done' }});
    const btnAfter = getEl('btn-rerender-manim').innerHTML;
    console.log(JSON.stringify({{
        slotHtml, payload, btnDuring, statusDuring, hasProgressClass, btnAfter
    }}));
}})();
"""
        proc = subprocess.run([node, "-e", js_harness],
                              capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout.strip())
        self.assertIn("lf-cfg-diagram-text", out["slotHtml"])
        self.assertIn("Short custom diagram text", out["slotHtml"])
        self.assertEqual(out["payload"]["kind"], "diagram")
        self.assertEqual(out["payload"]["diagram_text"], "Totally different user text")
        self.assertTrue(out["hasProgressClass"])
        self.assertIn("45%", out["btnDuring"])
        self.assertIn("render scene 3/6", out["btnDuring"])
        self.assertIn("Part 1: render scene 3/6 — 45%", out["statusDuring"])
        self.assertEqual(out["btnAfter"], "Re-render")

    def test_v1_v2_v3_single_footer_all_kinds_and_design_artifacts_preserves_stored_design(self):
        import io
        import json
        import tempfile
        import threading
        import beats_server as BS
        import ddma as D
        import manim_fresh_design as F

        # V1 & V2: Single footer for DIAGRAM, FORMULA, and ANCHOR in both the 740x740 Manim chrome
        # and the 1080x1920 compiled vertical ASS file (ddma.write_ass_file).
        with tempfile.TemporaryDirectory() as td:
            ass_manim = Path(td) / "manim.ass"
            ass_mosaic = Path(td) / "mosaic.ass"
            chunks = [{"start": 1.75, "end": 5.0, "text": "Clip one.", "words": [{"start": 1.75, "end": 3.0, "word": "Clip"}, {"start": 3.0, "end": 5.0, "word": "one."}]}]
            D.write_ass_file(chunks, str(ass_manim), body_duration=5.0, intro_offset=1.75, visual_source="manim")
            D.write_ass_file(chunks, str(ass_mosaic), body_duration=5.0, intro_offset=1.75, visual_source="mosaic")
            manim_ass_txt = ass_manim.read_text(encoding="utf-8")
            mosaic_ass_txt = ass_mosaic.read_text(encoding="utf-8")
            # Manim ASS must NOT emit the duplicate y=1355 "Archetype: KineticVector" / "deepDive podcast" footer
            self.assertNotIn("Archetype: KineticVector", manim_ass_txt)
            self.assertNotIn("1355", manim_ass_txt)
            # Mosaic ASS keeps its "Mosaic / deepDive podcast" footer
            self.assertIn("Mosaic", mosaic_ass_txt)
            self.assertIn("deepDive podcast", mosaic_ass_txt)

            # Check generated Manim code for DIAGRAM, FORMULA, and ANCHOR:
            # cover rectangle covers the base scene's y=-3.35..-3.65 sub-row, and only one canonical footer is drawn
            for kind_name, arch_label, extra in (
                ("diagram", "DIAGRAM", {"diagram": "groundzero", "diagram_text": "Is infinity a boundless horizon or a terminal wall?"}),
                ("formula", "FORMULA", {"equation_ref": 0}),
                ("anchor", "ANCHOR", {"anchor_label": "ULTIMATE ANCHOR", "anchor_hook": "Clip one, the ultimate anchor."}),
            ):
                art, _ = F.design_clip_artifact(
                    self.TR, "Ultimate Anchor", 60.0, self.CATALOG,
                    genai_mod=None, clip_num=1, kind=kind_name, **extra)
                for idx, st in enumerate(art["stages"], start=1):
                    st_c = dict(st)
                    st_c["_render_archetype"] = arch_label
                    st_c["_render_title"] = "Ultimate Anchor"
                    st_c["_render_ep"] = "250"
                    code = F.render_stage_manim_code(st_c, f"PedagogicalScene{idx}", 10.0)
                    self.assertIn("_cover = Rectangle(width=8.0, height=0.85", code)
                    self.assertIn(f'"{arch_label}"', code)
                    self.assertIn("Ep 250", code)
                    self.assertNotIn("KineticVector", code)

        # V3 (updated for Spec H2 XXVII Part C / V5):
        # Episode-wide Design artifacts (no clip_num) is now refused with HTTP 400,
        # while per-clip Design / Re-render (clip_num present) works and preserves stored designs.
        with tempfile.TemporaryDirectory() as td:
            old_ddma = BS.DDMA_DIR
            old_Load = BS._h2_load_episode_plan_clips
            old_Thread = threading.Thread
            try:
                fake_ddma = Path(td)
                sb_dir = fake_ddma / "projects" / "episode_250" / "storyboards"
                sb_dir.mkdir(parents=True, exist_ok=True)
                # Clip 1 has a stored customized Ground zero diagram design with custom diagram_text
                stored_sb_1 = {
                    "clip_num": 1,
                    "clip_title": "Ultimate Anchor",
                    "total_duration": 134.65,
                    "design": {
                        "kind": "diagram",
                        "title": "Ultimate Anchor",
                        "diagram": "groundzero",
                        "diagram_text": "Is infinity a boundless horizon or a terminal wall?",
                        "directive_report": "kind-forced: diagram; diagram-picked: groundzero; diagram-text: override",
                        "reports": ["kind-forced: diagram", "diagram-picked: groundzero", "diagram-text: override"],
                    },
                    "stages": [
                        {"start": 0.0, "end": 10.0, "kind": "title", "title": "Ultimate Anchor", "text": "Ultimate Anchor", "visual": {"type": "diagram", "diagram": "groundzero"}},
                        {"start": 10.0, "end": 134.65, "kind": "diagram", "title": "Ultimate Anchor", "text": "Is infinity a boundless horizon or a terminal wall?", "visual": {"type": "diagram", "diagram": "groundzero", "diagram_text": "Is infinity a boundless horizon or a terminal wall?"}},
                    ],
                    "scenes": [
                        {"start": 0.0, "end": 10.0, "kind": "title", "title": "Ultimate Anchor", "text": "Ultimate Anchor", "visual": {"type": "diagram", "diagram": "groundzero"}},
                        {"start": 10.0, "end": 134.65, "kind": "diagram", "title": "Ultimate Anchor", "text": "Is infinity a boundless horizon or a terminal wall?", "visual": {"type": "diagram", "diagram": "groundzero", "diagram_text": "Is infinity a boundless horizon or a terminal wall?"}},
                    ],
                }
                (sb_dir / "clip_1_storyboard.json").write_text(json.dumps(stored_sb_1), encoding="utf-8")
                BS.DDMA_DIR = fake_ddma
                BS._h2_load_episode_plan_clips = lambda ep: [
                    {"num": 1, "title": "Ultimate Anchor", "_caption_words": [{"start": 0.0, "end": 1.0, "word": "Clip"}]},
                    {"num": 2, "title": "Logic Bomb", "_caption_words": [{"start": 0.0, "end": 1.0, "word": "Logic"}]},
                ]
                class _NoopThread:
                    def __init__(self, *a, **kw):
                        pass
                    def start(self):
                        pass
                threading.Thread = _NoopThread

                # 1) Episode-wide call (no clip_num) is refused with HTTP 400
                raw_ep_body = json.dumps({"ep": "250"}).encode("utf-8")
                sent_ep = {}
                handler = BS.BeatsHandler.__new__(BS.BeatsHandler)
                handler.path = "/api/beats/design_artifacts"
                handler.headers = {"Content-Length": str(len(raw_ep_body))}
                handler.rfile = io.BytesIO(raw_ep_body)
                handler.send_json = lambda data, status=200, _s=sent_ep: _s.update({"status": status, "data": data})
                handler.do_POST()
                self.assertEqual(sent_ep.get("status"), 400)
                self.assertFalse(sent_ep["data"].get("success"))
                self.assertIn("Assemble Master", sent_ep["data"].get("error", ""))

                # 2) Per-clip re-render call on Clip 1 (has stored design): force_regen=False, rerender=True
                raw_c1_body = json.dumps({"ep": "250", "clip_num": 1, "rerender": True}).encode("utf-8")
                sent_c1 = {}
                handler1 = BS.BeatsHandler.__new__(BS.BeatsHandler)
                handler1.path = "/api/beats/design_artifacts"
                handler1.headers = {"Content-Length": str(len(raw_c1_body))}
                handler1.rfile = io.BytesIO(raw_c1_body)
                handler1.send_json = lambda data, status=200, _s=sent_c1: _s.update({"status": status, "data": data})
                handler1.do_POST()
                self.assertEqual(sent_c1.get("status"), 200)
                self.assertTrue(sent_c1["data"].get("success"))
                grp1 = BS.H2_DESIGN_GROUPS[sent_c1["data"]["group"]]
                job1 = grp1["jobs"][0]
                self.assertEqual(job1["clip"], 1)
                self.assertFalse(job1["force_regen"])
                self.assertTrue(job1["rerender"])

                # 3) Per-clip fresh design call on Clip 2: force_regen=True, rerender=False
                raw_c2_body = json.dumps({"ep": "250", "clip_num": 2}).encode("utf-8")
                sent_c2 = {}
                handler2 = BS.BeatsHandler.__new__(BS.BeatsHandler)
                handler2.path = "/api/beats/design_artifacts"
                handler2.headers = {"Content-Length": str(len(raw_c2_body))}
                handler2.rfile = io.BytesIO(raw_c2_body)
                handler2.send_json = lambda data, status=200, _s=sent_c2: _s.update({"status": status, "data": data})
                handler2.do_POST()
                self.assertEqual(sent_c2.get("status"), 200)
                self.assertTrue(sent_c2["data"].get("success"))
                grp2 = BS.H2_DESIGN_GROUPS[sent_c2["data"]["group"]]
                job2 = grp2["jobs"][0]
                self.assertEqual(job2["clip"], 2)
                self.assertTrue(job2["force_regen"])
                self.assertFalse(job2["rerender"])

                # Verify apply_configurator_overrides_to_storyboard preserves stored design when no overrides are sent
                sb_after, changed = F.apply_configurator_overrides_to_storyboard(
                    stored_sb_1, self.TR, "Ultimate Anchor", 134.65, self.CATALOG,
                    clip_num=1, ep_num="250")
                self.assertFalse(changed)
                self.assertEqual(sb_after["design"]["kind"], "diagram")
                self.assertEqual(sb_after["design"]["diagram"], "groundzero")
                self.assertEqual(sb_after["design"]["diagram_text"], "Is infinity a boundless horizon or a terminal wall?")
            finally:
                BS.DDMA_DIR = old_ddma
                BS._h2_load_episode_plan_clips = old_Load
                threading.Thread = old_Thread


class TestSpecH2XxviiPerClipMergeAndAssembleMaster(unittest.TestCase):
    """Spec H2 XXVII (Issue 160) verification tests V1–V5:
    - V1: Per-clip Manim+Mosaic composite merge on Manim arrival + player serves merged segment.
    - V2: 'waiting for Mosaic run' when Mosaic run is absent + automatic merge when run lands.
    - V3: Re-render re-merges the canonical segment atomically (temp + rename).
    - V4: Assemble Master stitches all merged segments in clip order + refuses with clear per-clip list if any clip is unmerged.
    - V5: 'Design artifacts' batch button/endpoint removed; 'Assemble Master' button + live percentage progress on initiating buttons.
    """

    @staticmethod
    def _make_test_media(fake_ddma: Path, fake_hub: Path, ep: str = "250"):
        import subprocess
        assets = fake_ddma / "assets"
        clips_dir = fake_ddma / "clips"
        sb_dir = fake_ddma / "projects" / f"episode_{ep}" / "storyboards"
        runs_dir = fake_hub / "episodes" / ep
        hub_video = fake_hub / "video"
        for d in (assets, clips_dir, sb_dir, runs_dir, hub_video):
            d.mkdir(parents=True, exist_ok=True)
        chrome = assets / f"chrome_{ep}.png"
        strip = assets / f"strip_{ep}.mp4"
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "color=c=black:s=1920x1080:d=0.1", "-frames:v", "1", str(chrome)],
            check=True,
        )
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "color=c=0x112233:s=1920x170:r=24:d=1.0",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", str(strip)],
            check=True,
        )
        return chrome, strip, clips_dir, sb_dir, runs_dir, hub_video

    @staticmethod
    def _make_manim_mp4(dest: Path, color: str = "0x000000", duration: float = 2.0):
        import subprocess
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", f"color=c={color}:s=740x740:r=24:d={duration:.2f}",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", str(dest)],
            check=True,
        )

    @staticmethod
    def _make_mosaic_run_mp4(dest: Path, duration: float = 2.40, freq: int = 440):
        import subprocess
        dest.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error",
             "-f", "lavfi", "-i", f"color=c=0x223344:s=1080x1080:r=24:d={duration:.2f}",
             "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=44100:duration={duration:.2f}",
             "-c:v", "libx264", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-shortest", str(dest)],
            check=True,
        )

    @staticmethod
    def _probe_media(path: Path):
        import json
        import subprocess
        r = subprocess.run(
            ["ffprobe", "-v", "error",
             "-show_entries", "format=duration:stream=codec_type,width,height,duration",
             "-of", "json", str(path)],
            capture_output=True, text=True, check=True,
        )
        info = json.loads(r.stdout or "{}")
        streams = info.get("streams", [])
        v_stream = next((s for s in streams if s.get("codec_type") == "video"), {})
        a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
        dur = float(info.get("format", {}).get("duration") or v_stream.get("duration") or 0.0)
        return {
            "width": int(v_stream.get("width") or 0),
            "height": int(v_stream.get("height") or 0),
            "has_audio": a_stream is not None,
            "duration": dur,
        }

    def test_v1_v2_v3_per_clip_merge_waiting_for_mosaic_and_atomic_rerender(self):
        import io
        import json
        import tempfile
        import time
        import urllib.parse
        import beats_server as BS

        with tempfile.TemporaryDirectory() as td:
            old_ddma = BS.DDMA_DIR
            old_hub = BS.DD_HUB_ROOT
            old_load = BS._h2_load_episode_plan_clips
            try:
                fake_ddma = Path(td) / "ddma"
                fake_hub = Path(td) / "dd_hub"
                BS.DDMA_DIR = fake_ddma
                BS.DD_HUB_ROOT = fake_hub
                _, _, clips_dir, sb_dir, runs_dir, _ = self._make_test_media(fake_ddma, fake_hub, "250")

                # 14-clip plan for ep 250 so clip 5 footer center is "5/14"
                plan_clips = []
                for idx in range(1, 15):
                    entry = {
                        "num": idx,
                        "title": "Terminal Boundary" if idx == 5 else f"Part {idx}",
                        "_caption_words": [
                            {"start": 0.0, "end": 1.0, "word": "Terminal"},
                            {"start": 1.0, "end": 2.2, "word": "Boundary."},
                        ],
                    }
                    if idx == 5:
                        entry["mosaic_run_id"] = "run_clip5_ok"
                    plan_clips.append(entry)
                (fake_ddma / "projects" / "episode_250" / "plan.json").write_text(
                    json.dumps({"clips": plan_clips}), encoding="utf-8"
                )
                BS._h2_load_episode_plan_clips = lambda ep: json.loads(
                    (fake_ddma / "projects" / f"episode_{ep}" / "plan.json").read_text(encoding="utf-8")
                )["clips"]

                # V1: Clip 5 has BOTH Manim (DIAGRAM) and a Mosaic run (2.40s)
                manim_5 = clips_dir / "250-5-infographic.mp4"
                self._make_manim_mp4(manim_5, color="0x000000", duration=2.0)
                run_5 = runs_dir / "250-5-mosaic-run_clip5_ok.mp4"
                self._make_mosaic_run_mp4(run_5, duration=2.40, freq=440)
                run_5_probe = self._probe_media(run_5)

                (sb_dir / "clip_5_storyboard.json").write_text(
                    json.dumps({
                        "clip_num": 5,
                        "clip_title": "Terminal Boundary",
                        "total_duration": 2.40,
                        "design": {"kind": "diagram", "diagram": "numberline", "title": "Terminal Boundary"},
                        "stages": [{"start": 0.0, "end": 2.40, "kind": "diagram", "title": "Terminal Boundary"}],
                    }),
                    encoding="utf-8",
                )

                progress_trace = []
                job_5 = {"clip": 5, "status": "running", "progress": 78, "stage": "Manim ready"}
                merge_res_5 = BS._h2_merge_clip_after_manim("250", 5, job=job_5)
                progress_trace.append((job_5.get("progress"), job_5.get("stage"), job_5.get("merge_state")))

                self.assertEqual(merge_res_5["status"], "merged")
                seg_5 = H2.canonical_clip_segment_path(fake_ddma, "250", 5)
                self.assertEqual(seg_5, fake_ddma / "clips" / "250-5-segment.mp4")
                self.assertTrue(seg_5.exists())
                self.assertEqual(job_5["merge_state"], "merged")
                self.assertEqual(job_5["progress"], 100)

                # Probe merged segment: 1920x1080, audio present, duration matches Mosaic run
                seg_5_probe = self._probe_media(seg_5)
                self.assertEqual(seg_5_probe["width"], 1920)
                self.assertEqual(seg_5_probe["height"], 1080)
                self.assertTrue(seg_5_probe["has_audio"])
                self.assertAlmostEqual(seg_5_probe["duration"], run_5_probe["duration"], delta=0.12)

                # Check filter sidecar vf_5.txt for footer "5/14", Manim (220,130), Mosaic (960,130), no subtitles
                vf_5_txt = (fake_ddma / "scratch" / "250-merge" / "vf_5.txt").read_text(encoding="utf-8")
                self.assertIn("overlay=220:130", vf_5_txt)
                self.assertIn("overlay=960:130", vf_5_txt)
                self.assertNotIn("subtitles=", vf_5_txt)
                self.assertIn("text='5/14'", vf_5_txt)

                # Player fallback (find_clip_media) serves the 1920x1080 merged segment,
                # while find_manim_clip_media continues to serve ONLY the 740x740 Manim video.
                self.assertEqual(BS.find_clip_media("250", 5), seg_5)
                self.assertEqual(BS.find_manim_clip_media("250", 5), manim_5)

                # V2: Clip 6 has Manim rendered, but NO Mosaic run yet -> "waiting for Mosaic run" (not an error)
                manim_6 = clips_dir / "250-6-infographic.mp4"
                self._make_manim_mp4(manim_6, color="0x000000", duration=2.0)
                (sb_dir / "clip_6_storyboard.json").write_text(
                    json.dumps({
                        "clip_num": 6,
                        "clip_title": "Part 6",
                        "total_duration": 2.0,
                        "design": {"kind": "anchor", "anchor": {"label": "PART 6", "hook": "Hook 6"}},
                        "stages": [{"start": 0.0, "end": 2.0, "kind": "anchor", "title": "Part 6"}],
                    }),
                    encoding="utf-8",
                )
                job_6 = {"clip": 6, "status": "running", "progress": 78, "stage": "Manim ready"}
                merge_res_6 = BS._h2_merge_clip_after_manim("250", 6, job=job_6)
                self.assertEqual(merge_res_6["status"], "waiting_for_mosaic")
                self.assertEqual(job_6["merge_state"], "waiting_for_mosaic")
                self.assertEqual(job_6["stage"], "waiting for Mosaic run")
                self.assertFalse(H2.canonical_clip_segment_path(fake_ddma, "250", 6).exists())

                # Verify GET /api/beats/storyboard for clip 6 reports waiting_for_mosaic
                sb_sent_6 = {}
                h_sb6 = BS.BeatsHandler.__new__(BS.BeatsHandler)
                h_sb6.path = "/api/beats/storyboard?ep=250&clip_num=6"
                h_sb6.send_json = lambda data, status=200, _s=sb_sent_6: _s.update({"status": status, "data": data})
                h_sb6.do_GET()
                self.assertEqual(sb_sent_6.get("status"), 200)
                self.assertEqual(sb_sent_6["data"]["merge_status"]["state"], "waiting_for_mosaic")
                self.assertIn("waiting for Mosaic run", sb_sent_6["data"]["merge_status"]["reason"])

                # Now land a Mosaic run for clip 6 -> auto-merge triggers when storyboard is queried (A5)
                plan_clips[5]["mosaic_run_id"] = "run_clip6_landed"
                (fake_ddma / "projects" / "episode_250" / "plan.json").write_text(
                    json.dumps({"clips": plan_clips}), encoding="utf-8"
                )
                run_6 = runs_dir / "250-6-mosaic-run_clip6_landed.mp4"
                self._make_mosaic_run_mp4(run_6, duration=1.90, freq=520)

                sb_sent_6b = {}
                h_sb6b = BS.BeatsHandler.__new__(BS.BeatsHandler)
                h_sb6b.path = "/api/beats/storyboard?ep=250&clip_num=6"
                h_sb6b.send_json = lambda data, status=200, _s=sb_sent_6b: _s.update({"status": status, "data": data})
                h_sb6b.do_GET()
                self.assertEqual(sb_sent_6b.get("status"), 200)
                auto_grp = sb_sent_6b["data"].get("active_design_group")
                self.assertTrue(auto_grp)
                # Wait briefly for background auto-merge thread to finish
                deadline = time.time() + 15.0
                while time.time() < deadline:
                    if BS.H2_DESIGN_GROUPS.get(auto_grp, {}).get("finished"):
                        break
                    time.sleep(0.1)
                self.assertTrue(BS.H2_DESIGN_GROUPS[auto_grp]["finished"])
                seg_6 = H2.canonical_clip_segment_path(fake_ddma, "250", 6)
                self.assertTrue(seg_6.exists())
                self.assertEqual(self._probe_media(seg_6)["width"], 1920)

                # V3: Re-render Manim for clip 5 -> re-merges atomically (temp .part.mp4 + rename)
                old_seg5_mtime = seg_5.stat().st_mtime
                time.sleep(0.05)
                self._make_manim_mp4(manim_5, color="0x101010", duration=2.0)
                merge_res_5_re = BS._h2_merge_clip_after_manim("250", 5)
                self.assertEqual(merge_res_5_re["status"], "merged")
                self.assertTrue(seg_5.exists())
                self.assertFalse((seg_5.parent / "250-5-segment.part.mp4").exists())
                self.assertGreater(seg_5.stat().st_mtime, old_seg5_mtime)
                self.assertAlmostEqual(self._probe_media(seg_5)["duration"], run_5_probe["duration"], delta=0.12)
            finally:
                BS.DDMA_DIR = old_ddma
                BS.DD_HUB_ROOT = old_hub
                BS._h2_load_episode_plan_clips = old_load

    def test_v4_assemble_master_stitches_ordered_segments_and_refuses_when_missing(self):
        import io
        import json
        import tempfile
        import time
        import beats_server as BS

        with tempfile.TemporaryDirectory() as td:
            old_ddma = BS.DDMA_DIR
            old_hub = BS.DD_HUB_ROOT
            old_load = BS._h2_load_episode_plan_clips
            try:
                fake_ddma = Path(td) / "ddma"
                fake_hub = Path(td) / "dd_hub"
                BS.DDMA_DIR = fake_ddma
                BS.DD_HUB_ROOT = fake_hub
                _, _, clips_dir, _, runs_dir, hub_video = self._make_test_media(fake_ddma, fake_hub, "250")

                plan_clips = [
                    {
                        "num": 1,
                        "title": "Ultimate Anchor",
                        "mosaic_run_id": "run_c1",
                        "_caption_words": [{"start": 0.0, "end": 1.5, "word": "Anchor."}],
                    },
                    {
                        "num": 2,
                        "title": "Logic Bomb",
                        "mosaic_run_id": "run_c2",
                        "_caption_words": [{"start": 0.0, "end": 1.8, "word": "Logic."}],
                    },
                ]
                (fake_ddma / "projects" / "episode_250" / "plan.json").write_text(
                    json.dumps({"clips": plan_clips}), encoding="utf-8"
                )
                BS._h2_load_episode_plan_clips = lambda ep: plan_clips

                # Build both clips' Manim + Mosaic runs and merge them
                self._make_manim_mp4(clips_dir / "250-1-infographic.mp4", duration=1.80)
                self._make_mosaic_run_mp4(runs_dir / "250-1-mosaic-run_c1.mp4", duration=1.80, freq=400)
                self._make_manim_mp4(clips_dir / "250-2-infographic.mp4", duration=2.20)
                self._make_mosaic_run_mp4(runs_dir / "250-2-mosaic-run_c2.mp4", duration=2.20, freq=500)

                r1 = BS._h2_merge_clip_after_manim("250", 1)
                r2 = BS._h2_merge_clip_after_manim("250", 2)
                self.assertEqual(r1["status"], "merged")
                self.assertEqual(r2["status"], "merged")

                # Run Assemble Master via POST /api/beats/assemble_master (async background job)
                raw_body = json.dumps({"ep": "250"}).encode("utf-8")
                sent = {}
                h = BS.BeatsHandler.__new__(BS.BeatsHandler)
                h.path = "/api/beats/assemble_master"
                h.headers = {"Content-Length": str(len(raw_body))}
                h.rfile = io.BytesIO(raw_body)
                h.send_json = lambda data, status=200, _s=sent: _s.update({"status": status, "data": data})
                h.do_POST()
                self.assertEqual(sent.get("status"), 200)
                self.assertTrue(sent["data"].get("success"))
                job_id = sent["data"]["job_id"]

                # Poll GET /api/beats/assemble_status until finished
                deadline = time.time() + 15.0
                final_status = None
                while time.time() < deadline:
                    st_sent = {}
                    hs = BS.BeatsHandler.__new__(BS.BeatsHandler)
                    hs.path = f"/api/beats/assemble_status?job={job_id}"
                    hs.send_json = lambda data, status=200, _s=st_sent: _s.update({"status": status, "data": data})
                    hs.do_GET()
                    if st_sent["data"].get("finished"):
                        final_status = st_sent["data"]
                        break
                    time.sleep(0.05)

                self.assertIsNotNone(final_status)
                self.assertEqual(final_status["status"], "done")
                self.assertEqual(final_status["progress"], 100)

                master_path = BS.find_master_video("250")
                self.assertIsNotNone(master_path)
                self.assertTrue(master_path.exists())
                m_probe = self._probe_media(master_path)
                self.assertEqual(m_probe["width"], 1920)
                self.assertEqual(m_probe["height"], 1080)
                self.assertTrue(m_probe["has_audio"])
                self.assertAlmostEqual(m_probe["duration"], r1["duration"] + r2["duration"], delta=0.20)

                # Now remove clip 2's merged segment and run Assemble Master again -> must REFUSE (HTTP 409)
                for _mp in (hub_video / "podcast_250.mp4", clips_dir / "250-longform-master.mp4"):
                    if _mp.exists():
                        _mp.unlink()
                H2.canonical_clip_segment_path(fake_ddma, "250", 2).unlink()
                # Hub-first: the merge also uploaded clip 2's
                # segment+sidecar to the hub, so "unmerged" means gone
                # from BOTH homes (local cache + hub episodes/).
                for _hp in (
                    fake_hub / "episodes" / "250" / "250-2-segment.mp4",
                    fake_hub / "episodes" / "250" / "250-2-segment.json",
                    runs_dir / "250-2-segment.mp4",
                    runs_dir / "250-2-segment.json",
                ):
                    try:
                        if _hp.exists():
                            _hp.unlink()
                    except OSError:
                        pass

                sent_refuse = {}
                hr = BS.BeatsHandler.__new__(BS.BeatsHandler)
                hr.path = "/api/beats/assemble_master"
                hr.headers = {"Content-Length": str(len(raw_body))}
                hr.rfile = io.BytesIO(raw_body)
                hr.send_json = lambda data, status=200, _s=sent_refuse: _s.update({"status": status, "data": data})
                hr.do_POST()
                self.assertEqual(sent_refuse.get("status"), 409)
                self.assertFalse(sent_refuse["data"].get("success"))
                missing = sent_refuse["data"].get("missing_clips", [])
                self.assertEqual(len(missing), 1)
                self.assertEqual(missing[0]["clip"], 2)
                self.assertIn("Part 2", sent_refuse["data"].get("error", ""))
                # No partial master written
                self.assertIsNone(BS.find_master_video("250"))
            finally:
                BS.DDMA_DIR = old_ddma
                BS.DD_HUB_ROOT = old_hub
                BS._h2_load_episode_plan_clips = old_load

    def test_v5_design_artifacts_button_removed_and_assemble_master_progress_on_button(self):
        import json
        import shutil
        import subprocess
        beats_html = (Path(__file__).resolve().parent.parent / "beats.html").read_text(encoding="utf-8")
        self.assertNotIn('id="btn-design-artifacts"', beats_html)
        self.assertNotIn("designArtifacts('episode')", beats_html)
        self.assertIn('id="btn-assemble-master"', beats_html)
        self.assertIn('onclick="assembleEpisodeMaster()"', beats_html)
        self.assertIn("🎬 Assemble Master", beats_html)

        if shutil.which("node") is None:
            return
        script = r"""
const fs = require('fs');
const html = fs.readFileSync(__BEATS_HTML__, 'utf8');
function extractFn(name) {
    const start = html.indexOf('function ' + name + '(');
    const asyncStart = html.indexOf('async function ' + name + '(');
    const idx = (asyncStart !== -1 && (start === -1 || asyncStart < start)) ? asyncStart : start;
    if (idx === -1) throw new Error('Missing function ' + name);
    let depth = 0, i = html.indexOf('{', idx);
    for (; i < html.length; i++) {
        if (html[i] === '{') depth++;
        else if (html[i] === '}') {
            depth--;
            if (depth === 0) return html.slice(idx, i + 1);
        }
    }
    throw new Error('Unclosed ' + name);
}
const els = {
    'btn-assemble-master': {
        innerHTML: '🎬 Assemble Master',
        disabled: false,
        style: { props: {}, setProperty(k,v){this.props[k]=v;}, removeProperty(k){delete this.props[k];} },
        classList: { set: new Set(), add(c){this.set.add(c);}, remove(c){this.set.delete(c);} }
    },
    'btn-design-this-clip': {
        innerHTML: 'Design this clip',
        disabled: false,
        style: { props: {}, setProperty(k,v){this.props[k]=v;}, removeProperty(k){delete this.props[k];} },
        classList: { set: new Set(), add(c){this.set.add(c);}, remove(c){this.set.delete(c);} }
    },
    'btn-rerender-manim': {
        innerHTML: 'Re-render',
        disabled: false,
        style: { props: {}, setProperty(k,v){this.props[k]=v;}, removeProperty(k){delete this.props[k];} },
        classList: { set: new Set(), add(c){this.set.add(c);}, remove(c){this.set.delete(c);} }
    },
    'lf-rerender-progress-status': {
        innerHTML: '',
        textContent: '',
        style: { display: 'none' }
    }
};
const document = { getElementById: (id) => els[id] || null };
let lfActiveClipNum = 5;
let lfActiveJobsByClip = {};
let lfConfigState = { has_storyboard: true };
function normClipNum(n) { return Number(n); }
function escapeHtml(s) { return String(s || ''); }
eval(extractFn('setClipProgressState'));
eval(extractFn('syncActiveClipButtonProgress'));
eval(extractFn('setAssembleButtonProgress'));

setClipProgressState(5, { status: 'running', progress: 88, stage: 'merging (88%)' });
const designDuringMerge = els['btn-design-this-clip'].innerHTML;
const rerenderDuringMerge = els['btn-rerender-manim'].innerHTML;
setClipProgressState(5, { status: 'done', progress: 100, stage: 'merged' });
const designAfterMerge = els['btn-design-this-clip'].innerHTML;

setAssembleButtonProgress({ finished: false, status: 'running', progress: 60, stage: 'concatenating 14 segments into master' });
const assembleDuring = els['btn-assemble-master'].innerHTML;
const assemblePctProp = els['btn-assemble-master'].style.props['--progress'];
setAssembleButtonProgress(null);
const assembleAfter = els['btn-assemble-master'].innerHTML;

console.log(JSON.stringify({
    designDuringMerge,
    rerenderDuringMerge,
    designAfterMerge,
    assembleDuring,
    assemblePctProp,
    assembleAfter
}));
""".replace("__BEATS_HTML__", json.dumps(str(Path(__file__).resolve().parent.parent / "beats.html")))
        proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        out = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertIn("88%", out["designDuringMerge"])
        self.assertIn("merging", out["designDuringMerge"])
        self.assertIn("88%", out["rerenderDuringMerge"])
        self.assertEqual(out["designAfterMerge"], "Design this clip")
        self.assertIn("60%", out["assembleDuring"])
        self.assertIn("Assembling", out["assembleDuring"])
        self.assertEqual(out["assemblePctProp"], "60%")
        self.assertEqual(out["assembleAfter"], "🎬 Assemble Master")

    def test_v6_spec_h2_xxix_no_longform_captions_and_recentered_boxes_below_host_strip(self):
        import json
        import tempfile
        import ddma as D
        import manim_fresh_design as F

        # (b) Frame spec places the two 740x740 boxes at (220,130) and (960,130),
        # 10px below the 1920x120 host strip (not 110px below at y=230), and removes captions_band.
        spec = H2.composite_frame_spec()
        self.assertEqual(spec["frame"], (1920, 1080))
        self.assertEqual(spec["host_strip"]["size"], (1920, 120))
        self.assertIsNone(spec["captions_band"])
        self.assertEqual(H2.ART_POS, (220, 130))
        self.assertEqual(H2.MOS_POS, (960, 130))
        self.assertEqual(spec["middle_band"]["origins"]["art"], (220, 130))
        self.assertEqual(spec["middle_band"]["origins"]["mosaic"], (960, 130))
        self.assertLessEqual(spec["middle_band"]["origins"]["art"][1] - spec["host_strip"]["size"][1], 20)

        # (c) 740x740 Manim infographic suppresses spoken stage sentences (_sent) across all kinds,
        # while vertical shorts (ddma.write_ass_file) keep their ASS captions untouched.
        for kind_name, vis in (
            ("diagram", {"type": "diagram", "diagram": "groundzero"}),
            ("formula", {"type": "formula", "full": "a ( x - y ) = 0"}),
            ("anchor", {"type": "anchor", "label": "ULTIMATE ANCHOR", "hook": "Hook text."}),
            ("title", {"type": "title"}),
            ("links", {"type": "links", "link_platform": "spotify", "link_label": "Spotify", "link_url": "https://open.spotify.com/show/x"}),
        ):
            st = {
                "start": 0.0, "end": 10.0, "kind": kind_name,
                "title": "What Exactly Is Infinity",
                "text": "Spoken stage sentence that must never appear in the longform Manim pane.",
                "visual": vis,
                "_render_archetype": kind_name.upper() if kind_name != "title" else "DIAGRAM",
                "_render_title": "What Exactly Is Infinity",
                "_render_ep": "250",
            }
            code = F.render_stage_manim_code(st, "PedagogicalScene1", 10.0)
            self.assertNotIn("_sent", code)
            self.assertNotIn("Spoken stage sentence that must never appear", code)

        # (a) Segment build neither writes a caps_{n}.ass file nor applies a subtitles filter,
        # and overlays the two 740x740 boxes at (220,130) and (960,130).
        with tempfile.TemporaryDirectory() as td:
            fake_ddma = Path(td) / "ddma"
            fake_hub = Path(td) / "dd_hub"
            _, _, clips_dir, _, runs_dir, _ = self._make_test_media(fake_ddma, fake_hub, "250")

            for c_num in (0, 1):
                self._make_manim_mp4(clips_dir / f"250-{c_num}-infographic.mp4", duration=1.50)
                self._make_mosaic_run_mp4(runs_dir / f"250-{c_num}-mosaic-run_c{c_num}.mp4", duration=1.50)

            # Plant a stale caps_0.ass in the merge work dir to verify merge_clip_segment cleans it up
            merge_work = fake_ddma / "scratch" / "250-merge"
            merge_work.mkdir(parents=True, exist_ok=True)
            stale_caps = merge_work / "caps_0.ass"
            stale_caps.write_text("STALE ASS", encoding="utf-8")

            for c_num, exp_center in ((0, "text=''"), (1, "text='1/14'")):
                clip_dict = {
                    "num": c_num,
                    "title": f"Part {c_num}",
                    "mosaic_run_id": f"run_c{c_num}",
                    "_caption_words": [{"start": 0.0, "end": 1.0, "word": "Muted?"}],
                }
                res = H2.merge_clip_segment("250", clip_dict, 14, fake_ddma, fake_hub)
                self.assertEqual(res["status"], "merged")
                seg_p = Path(res["segment_path"])
                self.assertTrue(seg_p.exists())
                probe = self._probe_media(seg_p)
                self.assertEqual((probe["width"], probe["height"]), (1920, 1080))
                self.assertFalse((merge_work / f"caps_{c_num}.ass").exists())
                vf_txt = (merge_work / f"vf_{c_num}.txt").read_text(encoding="utf-8")
                self.assertNotIn("subtitles=", vf_txt)
                self.assertNotIn(".ass", vf_txt)
                self.assertIn("[base][art]overlay=220:130[tl]", vf_txt)
                self.assertIn("[tl][mos]overlay=960:130,", vf_txt)
                self.assertIn(exp_center, vf_txt)

            # Vertical short ASS writer (ddma.write_ass_file) still produces Dialogue captions for shorts
            short_ass = Path(td) / "short_250_0.ass"
            chunks = [{"start": 1.75, "end": 4.0, "text": "Short keeps captions.", "words": [{"start": 1.75, "end": 2.8, "word": "Short"}, {"start": 2.8, "end": 4.0, "word": "captions."}]}]
            D.write_ass_file(chunks, str(short_ass), body_duration=4.0, intro_offset=1.75, visual_source="manim")
            short_ass_txt = short_ass.read_text(encoding="utf-8")
            self.assertIn("Dialogue: 0,", short_ass_txt)
            self.assertIn("short", short_ass_txt.lower())
            self.assertIn("captions.", short_ass_txt.lower())


if __name__ == "__main__":
    unittest.main()
