import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from intro_outro import build_filter


class IntroOutroTests(unittest.TestCase):
    def test_turn_transition_and_fades(self):
        f = build_filter(524.0, intro_hold=7.0, fade=2.5, outro_hold=7.0,
                         transition_duration=10.0)
        self.assertIn("setpts=PTS*0.700000", f)
        self.assertIn("fade=t=out:st=7.000:d=2.500:alpha=1", f)
        # outro: reversed transition, fade-in starts fade+hold before end
        self.assertIn("reverse", f)
        self.assertIn("fade=t=in:st=514.500:d=2.500:alpha=1", f)
        self.assertIn("scale=1920:1080", f)

    def test_no_outro(self):
        f = build_filter(20.0, outro=False)
        self.assertNotIn("fade=t=in", f)
        self.assertNotIn("reverse", f)

    def test_bad_fade_rejected(self):
        with self.assertRaises(ValueError):
            build_filter(20.0, fade=0)


if __name__ == "__main__":
    unittest.main()
