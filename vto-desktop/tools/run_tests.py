"""Full unit test run for CI. The exit code reflects the test result only; afterwards it lists
threads/windows still alive and exits hard - like VTO itself does (main.py os._exit) - so a
native teardown problem in Qt/NDI/OpenCV at interpreter shutdown cannot mask the result.
faulthandler prints a traceback if anything crashes natively during the run."""
import faulthandler
import os
import sys
import threading
import unittest

faulthandler.enable()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
suite = unittest.defaultTestLoader.discover("tests")
result = unittest.TextTestRunner(verbosity=2).run(suite)
alive = [t.name for t in threading.enumerate() if t is not threading.main_thread()]
print(f"[teardown] threads still alive: {alive or 'none'}")
try:
    from PySide6.QtWidgets import QApplication

    if QApplication.instance():
        print(f"[teardown] top-level widgets left: {len(QApplication.topLevelWidgets())}")
except ImportError:
    pass
sys.stdout.flush()
sys.stderr.flush()
os._exit(0 if result.wasSuccessful() else 1)
