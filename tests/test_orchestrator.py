import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from argo_brownie_studio.orchestrator import check_brand

BRAND = {
    "show": "Brownie Studio",
    "hosts": [{"name": "Argo"}, {"name": "Brownie"}],
    "host_strip": ["ARGO", "BROWNIE"],
    "captions": False,
}


def manifest(**overrides):
    data = {
        "show": "Brownie Studio",
        "hosts": ["Argo", "Brownie"],
        "host_strip": ["ARGO", "BROWNIE"],
        "captions": False,
        "music_sting": {"status": "baked_into_chapter_audio"},
    }
    data.update(overrides)
    return data


class BrandCheckTests(unittest.TestCase):
    def test_brand_manifest_passes(self):
        self.assertEqual(check_brand(manifest(), BRAND), [])

    def test_unbaked_sting_and_wrong_strip_fail(self):
        errors = check_brand(
            manifest(host_strip=["SATOSHA", "SATOSHI"], music_sting={}), BRAND
        )
        self.assertTrue(any("host_strip" in e for e in errors))
        self.assertTrue(any("sting" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
