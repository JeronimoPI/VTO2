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


def ascii_text(text: str) -> str:
    """OpenCV fonts are ASCII only: 'Daniëlle Müller' -> 'Danielle Muller' (no '?')."""
    import unicodedata

    plain = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    return plain.replace("\u2212", "-").encode("ascii", "replace").decode()


def _caption(out: np.ndarray, text: str, s: float) -> None:
    """Athlete / attempt / measurement bar at the bottom-left. Too long: the NAME is shortened,
    the attempt, distance and verdict (the important part) always stay visible."""
    import cv2

    h, w = out.shape[:2]
    text = ascii_text(text)
    font, fs, th = cv2.FONT_HERSHEY_SIMPLEX, 0.9 * s, max(1, int(2 * s))
    room = w - 40 * s
    while fs > 0.3 and cv2.getTextSize(text, font, fs, th)[0][0] > room:
        fs *= 0.9                                    # shrink first
    parts = text.split("  |  ")
    while cv2.getTextSize(text, font, fs, th)[0][0] > room and len(parts) > 1:
        head = parts[0]
        if len(parts) > 4:                           # drop the club before cutting the name
            parts.pop(1)
        elif len(head) > 6:
            parts[0] = head[:max(3, len(head) - 4)].rstrip(".") + "..."
        else:
            break
        text = "  |  ".join(parts)
    (tw, tht), _ = cv2.getTextSize(text, font, fs, th)
    pad = max(2, int(12 * s))
    y1 = h - pad
    y0 = y1 - tht - 2 * pad
    bar = out[max(0, y0):y1, pad:min(w, pad + tw + 2 * pad)]
    bar[:] = (bar * 0.3).astype(np.uint8)
    cv2.putText(out, text, (2 * pad, y1 - pad), font, fs, (255, 255, 255), th, cv2.LINE_AA)


def label_frame(img: np.ndarray, tl: Timeline, v: int, caption: str = "", tag: bool = True) -> np.ndarray:
    import cv2

    out = img.copy()
    if not tag:
        if caption:
            _caption(out, caption, max(0.35, min(out.shape[0] / 1080.0,
                                                                                  out.shape[1] / 1920.0)))
        return out
    i, sub = tl.split(v)
    h, w = out.shape[:2]
    s = max(0.35, min(h / 1080.0, w / 1920.0))
    est = sub != 0
    tag = "TUSSENBEELD (geschat)" if est else "ORIGINEEL"
    info = (f"tussen #{i + 1}-#{min(i + 2, tl.n)}" if est else f"origineel #{i + 1}") + \
        f"   virtueel #{v + 1}/{tl.count}   {tl.time_ms(v):.3f} ms   {tl.fps:g} -> {tl.virtual_fps:g} fps ({tl.factor}x)"
    font, fs, th = cv2.FONT_HERSHEY_SIMPLEX, 0.8 * s, max(1, int(2 * s))
    (tw, tht), _ = cv2.getTextSize(tag, font, fs, th)
    (iw, _), _ = cv2.getTextSize(info, font, fs, th)
    pad, bh = max(2, int(10 * s)), tht + max(4, int(20 * s))
    x0, y0 = pad, pad
    one_line = x0 + tw + iw + 4 * pad <= w
    ix, iy = (x0 + tw + 2 * pad, y0) if one_line else (x0, y0 + bh)     # info under the tag if too wide
    bar = out[iy:iy + bh, ix:min(w, ix + iw + 2 * pad)]
    bar[:] = (bar * 0.35).astype(np.uint8)
    cv2.rectangle(out, (x0, y0), (x0 + tw + 2 * pad, y0 + bh), (0, 140, 255) if est else (70, 160, 30), -1)
    off = bh - max(2, int(10 * s))
    cv2.putText(out, tag, (x0 + pad, y0 + off), font, fs, (255, 255, 255), th, cv2.LINE_AA)
    cv2.putText(out, info, (ix + pad, iy + off), font, fs, (255, 255, 255), th, cv2.LINE_AA)
    if caption:
        _caption(out, caption, s)
    return out


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _open_writer(path: str, fps: float, size, protect=()):
    """Codecs for the chosen extension first. Never writes over a protected file (the clip,
    its raw copy) and never over an existing file other than the one the user picked."""
    import cv2

    base, want = os.path.splitext(os.path.abspath(path))
    order = [c for c in CODECS if c[1] == want.lower()] + [c for c in CODECS if c[1] != want.lower()]
    for fourcc, ext in order:
        cand = base + ext
        if any(_same(cand, p) for p in protect if p):
            raise ValueError("Dit is de originele clip; kies een andere bestandsnaam.")
        if not _same(cand, path) and os.path.exists(cand):
            continue
        for backend in writer_backends(fourcc):
            wr = cv2.VideoWriter(cand, backend, cv2.VideoWriter_fourcc(*fourcc), fps, size)
            if wr.isOpened():
                return wr, cand
            wr.release()
    raise RuntimeError(f"Geen video-encoder beschikbaar voor {size[0]}\u00d7{size[1]}.")


def export_slowmo(frame_fn: Callable[[int], np.ndarray], tl: Timeline, path: str, v_from: int, v_to: int,
                  out_fps: float = 30.0, label: bool = True,
                  progress: Optional[Callable[[int, int], None]] = None,
                  cancelled: Optional[Callable[[], bool]] = None, protect=(), caption: str = "") -> str:
    """Write virtual frames v_from..v_to at out_fps. Returns the written path (.mp4 or .avi)."""
    v_from, v_to = max(0, int(v_from)), min(tl.count - 1, int(v_to))
    if v_to < v_from:
        raise ValueError("Leeg fragment.")
    if any(_same(path, p) for p in protect if p):
        raise ValueError("Dit is de originele clip; kies een andere bestandsnaam.")
    check_folder_writable(os.path.dirname(os.path.abspath(path)))
    first = frame_fn(v_from)
    h, w = first.shape[:2]
    writer, written = _open_writer(path, float(out_fps), (w, h), protect)
    total = v_to - v_from + 1
    try:
        for n, v in enumerate(range(v_from, v_to + 1)):
            if cancelled and cancelled():
                raise ExportCancelled()
            img = first if v == v_from else frame_fn(v)
            writer.write(label_frame(img, tl, v, caption, tag=label) if (label or caption) else img)
            if progress:
                progress(n + 1, total)
    except BaseException:
        writer.release()
        if os.path.exists(written):
            os.remove(written)
        raise
    writer.release()
    if not _readable(written):
        os.remove(written)
        raise RuntimeError("De slow-motion video kon niet worden teruggelezen.")
    return written


def slowdown(tl: Timeline, out_fps: float) -> float:
    """How many times slower than real time the export plays."""
    return tl.virtual_fps / out_fps if out_fps else 1.0
