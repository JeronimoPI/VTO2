"""Clip file naming: fixed prefix + auto-incrementing 3-digit sequence number.

Example: prefix 'VTO_sprong' -> 'VTO_sprong_001.mp4', 'VTO_sprong_002.mp4', ...
Pure stdlib so it is unit-testable without any media libraries.
"""
from __future__ import annotations

import os
import re

DEFAULT_EXT = "mp4"


def build_clip_name(prefix: str, seq: int, ext: str = DEFAULT_EXT) -> str:
    prefix = (prefix or "clip").strip() or "clip"
    ext = ext.lstrip(".")
    return f"{prefix}_{seq:03d}.{ext}"


def clip_path(folder: str, prefix: str, seq: int, ext: str = DEFAULT_EXT) -> str:
    return os.path.join(folder, build_clip_name(prefix, seq, ext))


def next_sequence_in_folder(folder: str, prefix: str, ext: str = DEFAULT_EXT) -> int:
    """Return the next free sequence number by scanning existing files in folder.

    Finds files matching '<prefix>_<digits>.<ext>' and returns max(found) + 1, or 1 if
    the folder is empty / missing. This makes numbering robust even if the stored
    counter is lost.
    """
    if not folder or not os.path.isdir(folder):
        return 1
    ext = ext.lstrip(".")
    # Clips fall back to .avi when no MP4 encoder exists; count both.
    exts = {ext, "mp4", "avi"} if ext in ("mp4", "avi") else {ext}
    pattern = re.compile(
        r"^" + re.escape((prefix or "clip").strip() or "clip") + r"_(\d+)\.("
        + "|".join(re.escape(e) for e in sorted(exts)) + r")$",
        re.IGNORECASE,
    )
    highest = 0
    for name in os.listdir(folder):
        m = pattern.match(name)
        if m:
            highest = max(highest, int(m.group(1)))
    return highest + 1


def next_photo_path(folder: str, base: str, ext: str = "png") -> str:
    """Next free '<base>_foto_NN.<ext>' path in folder (01, 02, ...)."""
    base = (base or "foto").strip() or "foto"
    ext = ext.lstrip(".")
    pattern = re.compile(r"^" + re.escape(base) + r"_foto_(\d+)\." + re.escape(ext) + r"$", re.IGNORECASE)
    highest = 0
    if os.path.isdir(folder):
        for name in os.listdir(folder):
            m = pattern.match(name)
            if m:
                highest = max(highest, int(m.group(1)))
    return os.path.join(folder, f"{base}_foto_{highest + 1:02d}.{ext}")
