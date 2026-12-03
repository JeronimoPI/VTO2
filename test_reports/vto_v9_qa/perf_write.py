import os, sys, tempfile, time
sys.path.insert(0, "/app/vto-desktop")
import numpy as np
from vto.video import recorder

rng = np.random.default_rng(0)
base = rng.integers(0, 255, (1080, 1920, 3), dtype=np.uint8)
frames = [np.roll(base, i * 4, axis=1) for i in range(240)]


def burn(f):
    o = f.copy()
    o[:, 950:956] = (0, 0, 255)
    return o


for fps in (120.0, 119.87):
    with tempfile.TemporaryDirectory() as d:
        t = time.time()
        p = recorder.write_clip_pair(frames, os.path.join(d, "a.mp4"), fps, burn)
        dt = time.time() - t
        print(f"fps={fps} -> {os.path.basename(p)} {os.path.getsize(p)/1e6:.1f} MB, 240 frames 1080p pair in {dt:.1f}s "
              f"(=> ~{dt*4:.0f}s for 960 frames)")
