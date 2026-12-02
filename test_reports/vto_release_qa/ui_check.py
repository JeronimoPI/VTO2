"""Offscreen MainWindow checks: title, update notice, skip logic, Help menu, showEvent scheduling."""
import os, sys, tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.getcwd())
from PySide6.QtWidgets import QApplication, QMessageBox
from PySide6.QtCore import QTimer
app = QApplication.instance() or QApplication([])
from vto.config import Config
from vto.ui.main_window import MainWindow
from vto import version

res = []
def check(name, cond, extra=""):
    res.append(cond); print(("PASS " if cond else "FAIL ") + name, extra)

tmp = tempfile.mkdtemp()
cfg = Config(os.path.join(tmp, "cfg.json"))
w = MainWindow(cfg)
title = w.windowTitle()
print("TITLE:", repr(title))
if version._bi is not None:
    exp = f"VTO — Video Take-Off  ·  v1.2.0  ·  build {version.get_build_date()}"
    check("title with build info", title == exp, exp)
    check("repo", version.get_repo() == "o/r")
    check("commit", version.get_commit() == "abc123")
else:
    check("dev title", "ontwikkelversie" in title and "v0.1.0-dev" in title)

# Help menu
acts = []
for m in w.menuBar().actions():
    if m.menu():
        acts += [a.text() for a in m.menu().actions()]
check("help menu actions", "Controleren op updates…" in acts and "Over VTO" in acts, str(acts))

captured = []
def fake_exec(self):
    captured.append((self.text(), [b.text() for b in self.buttons()]))
    return 0
QMessageBox.exec = fake_exec
infos = []
QMessageBox.information = staticmethod(lambda *a, **k: infos.append(a[2] if len(a) > 2 else k))
rel = {"tag": "v9.0.0", "version": "9.0.0", "name": "VTO 9", "notes": "n", "page_url": "p", "download_url": "d", "asset_name": ""}
w._update_manual = False
w._on_update_checked(rel, "")
check("startup notice shown", len(captured) == 1 and "VTO 9.0.0 is beschikbaar" in captured[0][0], str(captured))
if captured:
    check("buttons", set(["Downloaden", "Later", "Deze versie overslaan"]) <= set(captured[0][1]), str(captured[0][1]))
cfg.update("updates", skip_version="9.0.0")
captured.clear(); w._on_update_checked(rel, "")
check("skipped at startup", captured == [])
w._update_manual = True; w._on_update_checked(rel, "")
check("manual still shows skipped version", len(captured) == 1)
captured.clear(); w._update_manual = False; w._on_update_checked(None, "msg")
check("None at startup silent", captured == [] and infos == [])
w._update_manual = True; w._on_update_checked(None, "msg")
check("None manual info box", infos == ["msg"], str(infos))
infos.clear(); w._on_update_checked(None, "")
check("None manual up-to-date text", infos and "nieuwste versie" in infos[0], str(infos))

# showEvent scheduling
calls = []
orig = QTimer.singleShot
def fake_single(ms, fn, *a):
    calls.append((ms, getattr(fn, "__name__", str(fn))))
QTimer.singleShot = staticmethod(fake_single)
for flag, expect in ((True, True), (False, False)):
    calls.clear()
    c2 = Config(os.path.join(tmp, f"c{flag}.json")); c2.update("updates", check_on_start=flag)
    w2 = MainWindow(c2); w2.show(); app.processEvents()
    has = any(n == "_check_updates" for _, n in calls)
    check(f"showEvent check_on_start={flag}", has == expect, str(calls))
    w2.hide(); w2.show(); app.processEvents()
    check(f"only once (flag={flag})", sum(1 for _, n in calls if n == "_check_updates") == (1 if expect else 0))
QTimer.singleShot = orig
print("RESULT", sum(res), "/", len(res))
os._exit(0)
