import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from PIL import Image

from render_90s import (MOUTH_BOXES, apply_flaky_mouths, chapter_states,
                        mmss, mouth_phase_at, slug)


class Render90sTests(unittest.TestCase):
    def test_states_cover_chapter(self):
        chapter = {
            "duration_secs": 100.0,
            "sting_start_secs": 94.0,
            "talking_points": [
                {"title": "a", "start_secs": 5.0},
                {"title": "b", "start_secs": 40.0},
            ],
        }
        states = chapter_states(chapter)
        self.assertEqual(states[0], (0.0, 5.0, None))
        self.assertEqual(states[1], (5.0, 40.0, 0))
        self.assertEqual(states[2], (40.0, 94.0, 1))
        self.assertEqual(states[3], (94.0, 100.0, None))
        self.assertAlmostEqual(sum(e - s for s, e, _ in states), 100.0)

    def test_flaky_mouth_phases(self):
        phases = {mouth_phase_at(t / 5) for t in range(200)}
        self.assertEqual(phases, {0, 1, 2, 3})
        # Deterministic and mostly frozen/clean.
        seq = [mouth_phase_at(t / 5) for t in range(100)]
        self.assertEqual(seq, [mouth_phase_at(t / 5) for t in range(100)])
        self.assertGreater(seq.count(0), 40)

    def test_flaky_mouth_patch_only_touches_mouths(self):
        img = Image.new("RGB", (1920, 1080), (10, 20, 30))
        for box in MOUTH_BOXES:
            for x in range(box[0], box[2], 4):
                for y in range(box[1], box[3], 4):
                    img.putpixel((x, y), (250, 240, 230))
        self.assertIs(apply_flaky_mouths(img, 0), img)
        out = apply_flaky_mouths(img, 2)
        self.assertEqual(out.getpixel((100, 100)), (10, 20, 30))
        self.assertNotEqual(out.crop(MOUTH_BOXES[0]).tobytes(),
                            img.crop(MOUTH_BOXES[0]).tobytes())

    def test_helpers(self):
        self.assertEqual(mmss(492.87), "08:13")
        self.assertEqual(slug("Your Trusted Chrome"), "YOUR_TRUSTED_CHROME")


if __name__ == "__main__":
    unittest.main()
