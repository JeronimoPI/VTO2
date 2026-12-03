"""Version, build date and source repository of this VTO build.

`vto/_build_info.py` is written by CI (tools/write_build_info.py) just before packaging.
When running from source it does not exist and VTO reports a development build.
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

from . import __version__

try:  # generated at build time
    from . import _build_info as _bi  # type: ignore
except ImportError:  # running from source
    _bi = None


def get_version() -> str:
    return getattr(_bi, "VERSION", "") or f"{__version__}-dev"


def get_build_date() -> str:
    return getattr(_bi, "BUILD_DATE", "") or ""


def get_repo() -> str:
    """'owner/name' of the GitHub repository this build came from ('' when unknown)."""
    return getattr(_bi, "REPO", "") or ""


def get_update_repo() -> str:
    """Public repository with the installers (source repo may be private)."""
    return getattr(_bi, "UPDATE_REPO", "") or get_repo()


def get_commit() -> str:
    return getattr(_bi, "COMMIT", "") or ""


def is_release() -> bool:
    return parse_version(get_version())[1] == ()


def window_title(base: str = "VTO — Video Take-Off") -> str:
    parts = [base, f"v{get_version()}"]
    date = get_build_date()
    parts.append(f"build {date}" if date else "ontwikkelversie")
    return "  ·  ".join(parts)


def parse_version(text: str) -> Tuple[Tuple[int, int, int], tuple]:
    """'v1.2.3' -> ((1,2,3), ()); '1.2.3-dev.7' -> ((1,2,3), ('dev', 7))."""
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-.+]?(.*))?$", (text or "").strip())
    if not m:
        return (0, 0, 0), ("invalid",)
    pre = tuple(int(p) if p.isdigit() else p for p in re.split(r"[.\-+]", m.group(4))) if m.group(4) else ()
    return (int(m.group(1)), int(m.group(2)), int(m.group(3))), pre


def is_newer(candidate: str, current: Optional[str] = None) -> bool:
    """True when `candidate` (a release tag) is newer than `current`.

    A pre-release/dev build of 1.2.3 counts as older than the 1.2.3 release.
    """
    c_base, c_pre = parse_version(candidate)
    if c_pre == ("invalid",):
        return False
    o_base, o_pre = parse_version(current or get_version())
    if c_base != o_base:
        return c_base > o_base
    return bool(o_pre) and not c_pre
