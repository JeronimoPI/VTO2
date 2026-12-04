"""Mutation check: the display-throttle tests must FAIL for known-bad rules.
Usage (from vto-desktop/): python tools/check_throttle_mutants.py   -> exit 1 if a mutant survives."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from vto.video import capture as c  # noqa: E402

NS = c.NS


class LegacyReset(c.DisplayThrottle):          # 0.9 margin, deadline reset to arrival (v0.3.3-rc)
    def due(self, now):
        if self._next is None or now - self._next >= 0.9 * self.interval:
            self._next = now
            return True
        return False


class LegacyExact(c.DisplayThrottle):          # exact float 1/60 threshold (v0.3.2)
    def due(self, now):
        t = now / NS
        if self._next is None or t - self._next >= 1 / 60:
            self._next = t
            return True
        return False


class NoThrottle(c.DisplayThrottle):
    def due(self, now):
        return True


class NoGridAdvance(c.DisplayThrottle):        # grid without lateness handling: catch-up bursts
    def due(self, now):
        if self._next is not None and now < self._next - self.tolerance:
            return False
        self._next = (now if self._next is None else self._next) + self.interval
        return True


class ResyncHalfLate(c.DisplayThrottle):       # first grid fix: restart grid when > interval/2 late
    def due(self, now):
        if self._next is not None and now < self._next - self.tolerance:
            return False
        if self._next is None or now - self._next > self.interval // 2:
            self._next = now + self.interval
        else:
            self._next += self.interval
        return True


TESTS = ["TestDisplayThrottle", "TestCaptureLoopDeterministic"]


def run(mutant):
    real = c.DisplayThrottle
    c.DisplayThrottle = mutant
    try:
        import tests.test_v9 as t
        suite = unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(getattr(t, n)) for n in TESTS)
        with open(os.devnull, "w") as null:
            res = unittest.TextTestRunner(verbosity=0, stream=null).run(suite)
        # the regression-detector test itself does not use DisplayThrottle: ignore it
        bad = [x[0].id().split(".")[-1] for x in res.failures + res.errors]
        return bad
    finally:
        c.DisplayThrottle = real


def main():
    survived = []
    for m in (LegacyReset, LegacyExact, NoThrottle, NoGridAdvance, ResyncHalfLate):
        caught = run(m)
        print(f"{m.__name__:14s} caught by {len(caught)} test(s): {caught}")
        if not caught:
            survived.append(m.__name__)
    if survived:
        print("SURVIVING MUTANTS:", survived)
        return 1
    print("All mutants detected.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
