import os
import tempfile
import unittest

from vto.core import naming


class TestNaming(unittest.TestCase):
    def test_build_clip_name_padding(self):
        self.assertEqual(naming.build_clip_name("VTO_sprong", 1), "VTO_sprong_001.mp4")
        self.assertEqual(naming.build_clip_name("VTO_sprong", 42), "VTO_sprong_042.mp4")
        self.assertEqual(naming.build_clip_name("x", 1234), "x_1234.mp4")

    def test_build_clip_name_fallback_prefix(self):
        self.assertEqual(naming.build_clip_name("", 1), "clip_001.mp4")

    def test_next_sequence_empty_folder(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(naming.next_sequence_in_folder(d, "VTO_sprong"), 1)

    def test_next_sequence_missing_folder(self):
        self.assertEqual(naming.next_sequence_in_folder("/no/such/dir", "x"), 1)

    def test_next_sequence_scans_existing(self):
        with tempfile.TemporaryDirectory() as d:
            for seq in (1, 2, 5):
                open(os.path.join(d, naming.build_clip_name("VTO_sprong", seq)), "w").close()
            # Unrelated files must be ignored.
            open(os.path.join(d, "other_010.mp4"), "w").close()
            open(os.path.join(d, "VTO_sprong_notanumber.mp4"), "w").close()
            self.assertEqual(naming.next_sequence_in_folder(d, "VTO_sprong"), 6)

    def test_clip_path(self):
        p = naming.clip_path("/tmp/clips", "VTO_sprong", 3)
        self.assertEqual(p, os.path.join("/tmp/clips", "VTO_sprong_003.mp4"))


if __name__ == "__main__":
    unittest.main()
