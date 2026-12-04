"""Adversarial QA checks for DisplayThrottle / LatestFrame / CaptureThread._on_frame (iteration 6).
Run from /app/vto-desktop: QT_QPA_PLATFORM=offscreen python3 /app/test_reports/vto_v10_qa/adversarial_throttle.py"""
import os
import random
import sys
import threading
import unittest
import unittest.mock

sys.path.insert(0, "/app/vto-desktop")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402

from vto.video import capture as c  # noqa: E402

NS = c.NS


def stamps_for(fps, seconds, jitter_ns=0, seed=0, start=0):
    rnd = random.Random(seed)
    n = int(fps * seconds)
    out, last = [], -1
    for i in range(n):
        t = start + (i * NS * 1000) // round(fps * 1000)
        if jitter_ns:
            t += rnd.randint(-jitter_ns, jitter_ns)
        t = max(t, last + 1)
        out.append(t)
        last = t
    return out


def shown_for(stamps):
    th = c.DisplayThrottle()
    return [t for t in stamps if th.due(t)]


def max_in_window(shown, window=NS):
    j, best = 0, 0
    for i, t in enumerate(shown):
        while shown[j] <= t - window:
            j += 1
        best = max(best, i - j + 1)
    return best


class TestRates(unittest.TestCase):
    RATES = [23.976, 24, 25, 29.97, 30, 48, 50, 59.94, 60, 60.5, 61, 70, 72, 75, 90, 100,
             119.88, 120, 144, 165, 200, 239.76, 240, 300, 1000]

    def test_long_run_rate(self):
        report = []
        for fps in self.RATES:
            for jitter in (0, 1_000_000, 3_000_000):
                st = stamps_for(fps, 60, jitter, seed=int(fps * 7))
                sh = shown_for(st)
                dur = (st[-1] - st[0]) / NS
                rate = (len(sh) - 1) / dur
                win = max_in_window(sh)
                report.append((fps, jitter, round(rate, 2), win))
                self.assertLessEqual(win, 61, (fps, jitter, win))
                self.assertLessEqual(rate, 60.05, (fps, jitter, rate))
                expect = min(fps, 60.0)
                # flag rates that fall clearly short of min(src, 60)
                if rate < expect * 0.97:
                    print(f"  LOW: src {fps} jitter {jitter/1e6}ms -> {rate:.2f} shown/s (expect ~{expect})")
        for r in report:
            if r[1] == 0:
                print("  src %-8s jitter0 -> %6.2f shown/s, max/1s-window %d" % (r[0], r[2], r[3]))

    def test_exact_counts_no_drift_10min(self):
        for fps, expect in ((120, 60), (240, 60), (239.76, 60), (119.88, 60), (144, 60)):
            st = stamps_for(fps, 600)
            sh = shown_for(st)
            rate = (len(sh) - 1) / ((st[-1] - st[0]) / NS)
            self.assertAlmostEqual(rate, min(expect, fps * 1.0), delta=0.2, msg=(fps, rate))

    def test_large_start_timestamp(self):
        # perf_counter_ns can be huge (days of uptime)
        st = stamps_for(120, 10, start=10**15 + 123)
        sh = shown_for(st)
        self.assertEqual(len(sh), 600)

    def test_min_gap(self):
        gaps = []
        for fps in (120, 240, 1000):
            st = stamps_for(fps, 30, 3_000_000, seed=3)
            sh = shown_for(st)
            gaps.append(min(b - a for a, b in zip(sh, sh[1:])) / 1e6)
        print("  min gap between shown frames (ms, jittered 120/240/1000):", gaps)

    def test_adversarial_half_late_then_early(self):
        # frames placed at worst-case positions: late by just under interval/2 then early by tol
        th = c.DisplayThrottle()
        iv, tol, ml = th.interval, th.tolerance, th.max_late
        t, shown, g = 0, [], 0
        th.due(0)
        g = iv
        for _ in range(600):
            a = g + ml          # late, still on grid
            b = g + iv - tol    # earliest acceptable next
            for x in (a, b):
                if th.due(x):
                    shown.append(x)
            g += 2 * iv
        print("  adversarial pattern: max shown in 1s window =", max_in_window(shown),
              " min gap ms =", min(b - a for a, b in zip(shown, shown[1:])) / 1e6)
        self.assertLessEqual(max_in_window(shown), 61)

    def test_random_arrival_fuzz(self):
        rnd = random.Random(42)
        for trial in range(200):
            t, st = 0, []
            for _ in range(3000):
                t += rnd.choice([rnd.randint(0, 2_000_000), rnd.randint(2_000_000, 20_000_000),
                                 rnd.randint(0, 200_000_000) if rnd.random() < 0.01 else 4_166_667])
                st.append(t)
            sh = shown_for(st)
            self.assertLessEqual(max_in_window(sh), 61, trial)
            # monotone and subset
            self.assertTrue(all(a < b for a, b in zip(sh, sh[1:])))

    def test_after_stall_no_burst(self):
        th = c.DisplayThrottle()
        for i in range(60):
            th.due(i * NS // 120)
        # 2s stall then 50 frames back-to-back within 1ms
        base = 60 * NS // 120 + 2 * NS
        sh = [x for x in range(base, base + 1_000_000, 20_000) if th.due(x)]
        self.assertEqual(len(sh), 1)


class TestOnFrameDirect(unittest.TestCase):
    """Drive CaptureThread._on_frame directly with a simulated clock (no Qt loop)."""

    def _thread(self, clock):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        th = c.CaptureThread({"type": "device"}, pre_seconds=1.0, post_seconds=2.0, clock=clock)
        return th

    def test_recording_every_frame_and_preroll(self):
        now = [0]
        th = self._thread(lambda: now[0])
        th.fps = 239.76
        saved = []
        with __import__("unittest").mock.patch.object(c, "write_clip_pair",
                                                      lambda frames, path, fps, burn: saved.append((len(frames), fps)) or path):
            st = stamps_for(239.76, 6)
            frame = np.zeros((4, 4, 3), np.uint8)
            started = False
            for i, t in enumerate(st):
                now[0] = t
                if not started and t >= 2 * NS:
                    th.start_recording("/tmp/x.mp4")
                    started = True
                th._on_frame(frame, t)
            import time
            time.sleep(0.3)
        self.assertEqual(len(saved), 1)
        n, fps = saved[0]
        # 1 s pre-roll (~240) + 2 s post (~480)
        print("  239.76 fps clip:", n, "frames @", fps)
        self.assertAlmostEqual(n, 3 * 239.76, delta=3)
        self.assertAlmostEqual(fps, 239.76, delta=0.5)

    def test_mailbox_newest_frame(self):
        now = [0]
        th = self._thread(lambda: now[0])
        got = []
        th.frame_ready.connect(lambda f: got.append(int(f[0, 0, 0])))
        # GUI never runs during capture: 600 frames, then deliver
        for i in range(600):
            th._on_frame(np.full((2, 2, 3), i % 256, np.uint8), i * NS // 240)
        from PySide6.QtWidgets import QApplication
        QApplication.instance().processEvents()
        self.assertEqual(len(got), 1)
        # newest frame that passed the throttle (not necessarily frame 599)
        print("  newest delivered value:", got[0], "(last captured 599%256 =", 599 % 256, ")")

    def test_concurrent_put_take(self):
        lf = c.LatestFrame()
        stop = threading.Event()
        notifies, taken = [0], []

        def prod():
            for i in range(200000):
                if lf.put(i):
                    notifies[0] += 1
            stop.set()

        def cons():
            while True:
                done = stop.is_set()
                x = lf.take()
                if x is not None:
                    taken.append(x)
                elif done:
                    break
        a, b = threading.Thread(target=prod), threading.Thread(target=cons)
        a.start(); b.start(); a.join(); b.join()
        self.assertTrue(all(x < y for x, y in zip(taken, taken[1:])))
        self.assertEqual(taken[-1], 199999)
        self.assertGreaterEqual(notifies[0], len(taken))


if __name__ == "__main__":
    unittest.main(verbosity=2)
