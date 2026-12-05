"""Slow-motion export: originals + estimated in-between frames as a separate video, with a
burned-in label (ORIGINEEL / TUSSENBEELD (geschat), frame numbers, time). The clip itself and
its raw copy are never changed."""
from __future__ import annotations

import os
from typing import Callable, Optional

import numpy as np

from .interp import Timeline
from .recorder import CODECS, _readable, check_folder_writable, writer_backends


class ExportCancelled(Exception):
    pass


def label_frame(img: np.ndarray, tl: Timeline, v: int) -> np.ndarray:
    import cv2

    out = img.copy()
    i, sub = tl.split(v)
    h, w = out.shape[:2]
    s = max(0.5, h / 1080.0)
    est = sub != 0
    tag = "TUSSENBEELD (geschat)" if est else "ORIGINEEL"
    info = (f"tussen #{i + 1}-#{min(i + 2, tl.n)}" if est else f"origineel #{i + 1}") + \
        f"   virtueel #{v + 1}/{tl.count}   {tl.time_ms(v):.3f} ms   {tl.fps:g} -> {tl.virtual_fps:g} fps ({tl.factor}x)"
    font, fs, th = cv2.FONT_HERSHEY_SIMPLEX, 0.8 * s, max(1, int(2 * s))
    (tw, tht), _ = cv2.getTextSize(tag, font, fs, th)
    (iw, _), _ = cv2.getTextSize(info, font, fs, th)
    pad, bh = int(10 * s), tht + int(20 * s)
    x0, y0 = int(10 * s), int(10 * s)
    bar = out[y0:y0 + bh, x0:min(w, x0 + tw + iw + 4 * pad)]
    bar[:] = (bar * 0.35).astype(np.uint8)
    cv2.rectangle(out, (x0, y0), (x0 + tw + 2 * pad, y0 + bh), (0, 140, 255) if est else (70, 160, 30), -1)
    base = y0 + bh - int(10 * s)
    cv2.putText(out, tag, (x0 + pad, base), font, fs, (255, 255, 255), th, cv2.LINE_AA)
    cv2.putText(out, info, (x0 + tw + 3 * pad, base), font, fs, (255, 255, 255), th, cv2.LINE_AA)
    return out


def _open_writer(base: str, fps: float, size):
    import cv2

    for fourcc, ext in CODECS:
        for backend in writer_backends(fourcc):
            path = base + ext
            wr = cv2.VideoWriter(path, backend, cv2.VideoWriter_fourcc(*fourcc), fps, size)
            if wr.isOpened():
                return wr, path
            wr.release()
    raise RuntimeError(f"Geen video-encoder beschikbaar voor {size[0]}\u00d7{size[1]}.")


def export_slowmo(frame_fn: Callable[[int], np.ndarray], tl: Timeline, path: str, v_from: int, v_to: int,
                  out_fps: float = 30.0, label: bool = True,
                  progress: Optional[Callable[[int, int], None]] = None,
                  cancelled: Optional[Callable[[], bool]] = None) -> str:
    """Write virtual frames v_from..v_to at out_fps. Returns the written path (.mp4 or .avi)."""
    v_from, v_to = max(0, int(v_from)), min(tl.count - 1, int(v_to))
    if v_to < v_from:
        raise ValueError("Leeg fragment.")
    check_folder_writable(os.path.dirname(os.path.abspath(path)))
    first = frame_fn(v_from)
    h, w = first.shape[:2]
    writer, written = _open_writer(os.path.splitext(os.path.abspath(path))[0], float(out_fps), (w, h))
    total = v_to - v_from + 1
    try:
        for n, v in enumerate(range(v_from, v_to + 1)):
            if cancelled and cancelled():
                raise ExportCancelled()
            img = first if v == v_from else frame_fn(v)
            writer.write(label_frame(img, tl, v) if label else img)
            if progress:
                progress(n + 1, total)
    except BaseException:
        writer.release()
        if os.path.exists(written):
            os.remove(written)
        raise
    writer.release()
    if not _readable(written):
        raise RuntimeError("De slow-motion video kon niet worden teruggelezen.")
    return written


def slowdown(tl: Timeline, out_fps: float) -> float:
    """How many times slower than real time the export plays."""
    return tl.virtual_fps / out_fps if out_fps else 1.0
