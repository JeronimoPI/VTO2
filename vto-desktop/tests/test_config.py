import os
import tempfile
import unittest

from vto.config import Config, DEFAULTS


class TestConfig(unittest.TestCase):
    def test_defaults_when_missing(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Config(os.path.join(d, "settings.json"))
            self.assertEqual(cfg.get("name_prefix"), DEFAULTS["name_prefix"])
            self.assertEqual(cfg.get("sequence"), 1)

    def test_save_and_reload(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "settings.json")
            cfg = Config(path)
            cfg.set("name_prefix", "LONGJUMP")
            cfg.set("sequence", 7)
            cfg.update("camera", host="192.168.1.9", port=52381)
            cfg.save()

            reloaded = Config(path)
            self.assertEqual(reloaded.get("name_prefix"), "LONGJUMP")
            self.assertEqual(reloaded.get("sequence"), 7)
            self.assertEqual(reloaded.get("camera")["host"], "192.168.1.9")

    def test_merge_keeps_new_defaults(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "settings.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('{"name_prefix": "X"}')
            cfg = Config(path)
            # Missing keys fall back to defaults.
            self.assertEqual(cfg.get("name_prefix"), "X")
            self.assertIn("overlay", cfg.data)
            self.assertEqual(cfg.get("overlay")["alpha"], DEFAULTS["overlay"]["alpha"])

    def test_corrupt_file_falls_back(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "settings.json")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("{not valid json")
            cfg = Config(path)
            self.assertEqual(cfg.get("sequence"), 1)


if __name__ == "__main__":
    unittest.main()
