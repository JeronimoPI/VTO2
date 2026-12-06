"""QA (testing agent) retest of iteration 12 HIGH: settings import with bad look values never saves invalid values
and never stops the next MainWindow start; version type errors; colour validation; OSError on save; summary."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

from vto.config import Config  # noqa: E402
from vto.core import lines, settings_io  # noqa: E402
from vto.ui import shortcuts  # noqa: E402
from vto.ui.main_window import MainWindow  # noqa: E402

BAD_LINE = {"color": 123, "width": "abc", "opacity": "x", "style": ["dash"], "visible": 1, "junk": 5}
BAD_LOOK = {
    "null_line": BAD_LINE, "reference_line": {"color": "red", "width": float("inf"), "opacity": None},
    "measure_line": {"color": "#12345G", "width": [1], "opacity": {"a": 1}, "style": None},
    "magnifier": {"enabled": True, "factor": "abc"},
    "line_render": {"antialias": "yes", "hw_accel": True},
}


def _valid_style(test, kind, s):
    d = lines.LINE_DEFAULTS[kind]
    test.assertEqual(set(s), set(d))
    test.assertIsInstance(s["width"], float)
    test.assertTrue(lines.MIN_WIDTH <= s["width"] <= lines.MAX_WIDTH)
    test.assertTrue(0.0 <= s["opacity"] <= 1.0)
    test.assertIn(s["style"], lines.STYLES)
    test.assertTrue(lines._is_color(s["color"]))
    test.assertIsInstance(s["visible"], bool)


class _Win(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "settings.json")
        self.cfg = Config(self.path)
        self.cfg.set("updates", {"check_on_start": False})
        self.wins = []

    def tearDown(self):
        for w in self.wins:
            w.results.close()
            w.close()
        self.tmp.cleanup()

    def win(self, cfg=None):
        w = MainWindow(cfg or self.cfg)
        w._ndi_started = True
        self.wins.append(w)
        return w

    def write(self, data, name="in.vto-settings"):
        p = os.path.join(self.tmp.name, name)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        return p


# ---- core: read() sanitises ----------------------------------------------------------
class TestReadSanitises(_Win):
    def test_bad_look_values_sanitised(self):
        data = settings_io.read(self.write({"format": "vto-settings", "version": 1, "look": BAD_LOOK}))
        look = data["look"]
        for kind, key in lines.CONFIG_KEYS.items():
            _valid_style(self, kind, look[key])
            self.assertNotIn("junk", look[key])
        self.assertEqual(look["null_line"]["color"], lines.LINE_DEFAULTS["null"]["color"])
        self.assertEqual(look["magnifier"], {"enabled": True, "factor": 4})
        self.assertIsInstance(look["line_render"]["antialias"], bool)

    def test_version_types(self):
        for v in ([1], {"a": 1}, "abc", None):
            with self.subTest(v=v):
                p = self.write({"format": "vto-settings", "version": v})
                with self.assertRaises(ValueError) as cm:
                    settings_io.read(p)
                self.assertIn("beschadigd", str(cm.exception))

    def test_numeric_strings_and_clamps(self):
        p = self.write({"format": "vto-settings", "version": "1", "look": {
            "measure_line": {"width": "99", "opacity": -3, "color": "#ABCDEF"},
            "magnifier": {"factor": "8"}}})
        look = settings_io.read(p)["look"]
        self.assertEqual(look["measure_line"]["width"], lines.MAX_WIDTH)
        self.assertEqual(look["measure_line"]["opacity"], 0.0)
        self.assertEqual(look["measure_line"]["color"], "#ABCDEF")
        self.assertEqual(look["magnifier"]["factor"], 8)

    def test_non_dict_look_entries_ignored(self):
        p = self.write({"format": "vto-settings", "version": 1,
                        "look": {"null_line": "abc", "magnifier": 5, "unknown": {"x": 1}}})
        self.assertEqual(settings_io.read(p)["look"], {})

    def test_build_from_corrupt_config_does_not_crash(self):
        self.cfg.set("line_render", "garbage")
        out = settings_io.build(self.cfg, "x")
        self.assertNotIn("hw_accel", out["look"]["line_render"])


# ---- UI: import bad file then restart --------------------------------------------------
class TestImportThenRestart(_Win):
    def test_bad_values_never_saved_and_restart_ok(self):
        w = self.win()
        w._import_settings(self.write({"format": "vto-settings", "version": 1, "look": BAD_LOOK}))
        self.assertIn("Ge\u00efmporteerd", w.settings.io_label.text())
        on_disk = json.load(open(self.path, encoding="utf-8"))
        for kind, key in lines.CONFIG_KEYS.items():
            _valid_style(self, kind, on_disk[key])
        self.assertEqual(on_disk["magnifier"]["factor"], 4)
        self.assertIsInstance(on_disk["line_render"]["hw_accel"], bool)
        w2 = self.win(Config(self.path))   # next start must work
        self.assertEqual(w2.video._mag["factor"], 4)

    def test_corrupted_settings_json_still_starts(self):
        self.cfg.set("measure_line", {"width": "abc", "color": 5, "opacity": "x", "style": 3})
        self.cfg.set("null_line", "notadict")
        self.cfg.set("magnifier", {"factor": "abc", "enabled": "x"})
        self.cfg.set("line_render", [1, 2])
        self.cfg.save()
        try:
            w = self.win(Config(self.path))
        except Exception as exc:
            self.fail(f"start with corrupted settings.json raised {exc!r}")
        self.assertEqual(w.video._mag["factor"], 4)

    def test_oserror_on_save_is_reported(self):
        w = self.win()
        p = self.write({"format": "vto-settings", "version": 1, "shortcut_profiles": {"Jan": {"a": "b"}}})
        with mock.patch.object(type(self.cfg), "save", side_effect=PermissionError("denied")):
            try:
                w._import_settings(p)
            except Exception as exc:
                self.fail(f"OSError escaped: {exc!r}")
        self.assertTrue(w.settings.io_label.property("warn"))
        self.assertIn("mislukt", w.settings.io_label.text())

    def test_summary_does_not_count_standaard(self):
        w = self.win()
        p = self.write({"format": "vto-settings", "version": 1,
                        "shortcut_profiles": {shortcuts.STANDARD: {"a": "b"}}, "look": {}})
        w._import_settings(p)
        self.assertIn("niets om over te nemen", w.settings.io_label.text())
        self.assertNotIn(shortcuts.STANDARD, self.cfg.get("shortcut_profiles") or {})
        p2 = self.write({"format": "vto-settings", "version": 1,
                         "shortcut_profiles": {shortcuts.STANDARD: {}, "Piet": {"a": "b"}}}, "b.vto-settings")
        w._import_settings(p2)
        self.assertIn("1 profiel(en) toegevoegd", w.settings.io_label.text())


if __name__ == "__main__":
    unittest.main()
