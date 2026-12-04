"""Run the given tests N times in a row; exit 1 if any run fails.
Usage (from vto-desktop/): python tools/repeat_tests.py 20 tests.test_v9.TestCaptureLoopDeterministic ..."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main():
    n, names = int(sys.argv[1]), sys.argv[2:]
    failed = 0
    for i in range(1, n + 1):
        suite = unittest.defaultTestLoader.loadTestsFromNames(names)
        with open(os.devnull, "w") as null:
            res = unittest.TextTestRunner(stream=null, verbosity=0).run(suite)
        bad = [t.id() for t, _ in res.failures + res.errors]
        print(f"run {i:2d}/{n}: {res.testsRun} tests, {'OK' if not bad else 'FAILED ' + str(bad)}", flush=True)
        for _t, tb in res.failures + res.errors:
            print(tb)
        failed += bool(bad)
    print(f"{n - failed}/{n} runs passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
