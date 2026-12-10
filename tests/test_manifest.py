import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from argo_brownie_studio.manifest import validate_manifest


def chapter(words=300):
    return {
        "title": "Chapter",
        "talking_points": [
            {"title": f"Point {i}", "body": "Body"} for i in range(4)
        ],
        "turns": [
            {"speaker": "Argo", "text": " ".join(["word"] * (words // 2))},
            {"speaker": "Brownie", "text": " ".join(["word"] * (words - words // 2))},
        ],
    }


class ManifestTests(unittest.TestCase):
    def test_valid_manifest(self):
        data = {
            "title": "Title",
            "description": "Description",
            "thumbnail_text": "THUMB",
            "hosts": ["Argo", "Brownie"],
            "captions": False,
            "chapters": [chapter() for _ in range(4)],
        }
        self.assertEqual(validate_manifest(data), [])

    def test_short_intro_and_closing_chapters_are_valid(self):
        data = {
            "title": "Title",
            "description": "Description",
            "thumbnail_text": "THUMB",
            "hosts": ["Argo", "Brownie"],
            "captions": False,
            "chapters": [chapter(words) for words in (210, 232, 260, 269, 199)],
        }
        self.assertEqual(validate_manifest(data), [])

    def test_rejects_captions_and_wrong_hosts(self):
        data = {
            "title": "Title",
            "description": "Description",
            "thumbnail_text": "THUMB",
            "hosts": ["Satosha", "Satoshi"],
            "captions": True,
            "chapters": [chapter() for _ in range(4)],
        }
        errors = validate_manifest(data)
        self.assertTrue(any("hosts" in e for e in errors))
        self.assertTrue(any("captions" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
