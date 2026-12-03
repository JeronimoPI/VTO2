"""Check GitHub Releases for a newer VTO and pick the right installer for this machine.

Uses the public GitHub API (no token) on the public download repository (UPDATE_REPO, e.g.
owner/VTO-releases), so the source repository can stay private.
"""
from __future__ import annotations

import platform
import subprocess
import sys
from typing import Dict, List, Optional

from .version import get_update_repo, get_version, is_newer

API = "https://api.github.com/repos/{repo}/releases/latest"


class UpdateUnavailable(Exception):
    """No update information (private repo, no release yet, offline, ...)."""


def asset_keyword(system: Optional[str] = None, machine: Optional[str] = None) -> str:
    system = system or sys.platform
    machine = (machine or platform.machine()).lower()
    if system.startswith("win"):
        return "Windows-Setup"
    if system == "darwin":
        if machine in ("arm64", "aarch64") or _running_under_rosetta():
            return "macOS-AppleSilicon"
        return "macOS-Intel"
    return ""


def _running_under_rosetta() -> bool:
    if sys.platform != "darwin":
        return False
    try:
        out = subprocess.run(["sysctl", "-n", "sysctl.proc_translated"], capture_output=True,
                             text=True, timeout=2).stdout.strip()
        return out == "1"
    except Exception:  # noqa: BLE001
        return False


def pick_asset(assets: List[Dict], keyword: str) -> Optional[Dict]:
    if not keyword:
        return None
    for a in assets:
        if keyword.lower() in (a.get("name") or "").lower():
            return a
    return None


def plain_notes(body: str) -> str:
    """Release markdown -> short plain text for the update dialog."""
    import re

    lines = []
    for line in (body or "").splitlines():
        t = line.strip()
        if not t or t.lower().startswith(("**full changelog**", "## what's changed", "## wat is er nieuw")):
            continue
        t = re.sub(r"^[-*]\s+", "\u2022 ", t)
        t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
        t = re.sub(r"\s+by @\S+ in https?://\S+$", "", t)
        t = re.sub(r"[*`]", "", t)
        lines.append(t.lstrip("# "))
    return "\n".join(lines)


def parse_release(data: Dict, keyword: str) -> Dict:
    tag = data.get("tag_name") or ""
    asset = pick_asset(data.get("assets") or [], keyword)
    return {
        "tag": tag,
        "version": tag.lstrip("v"),
        "name": data.get("name") or tag,
        "notes": plain_notes(data.get("body") or ""),
        "page_url": data.get("html_url") or "",
        "download_url": (asset or {}).get("browser_download_url") or data.get("html_url") or "",
        "asset_name": (asset or {}).get("name") or "",
    }


def fetch_latest(repo: Optional[str] = None, timeout: float = 8.0) -> Dict:
    import requests

    repo = repo or get_update_repo()
    if not repo:
        raise UpdateUnavailable("Deze build weet niet uit welke GitHub-repository hij komt (ontwikkelversie).")
    try:
        resp = requests.get(API.format(repo=repo), timeout=timeout,
                            headers={"Accept": "application/vnd.github+json",
                                     "User-Agent": f"VTO/{get_version()}"})
    except requests.RequestException as exc:
        raise UpdateUnavailable(f"Geen verbinding met GitHub: {exc}")
    if resp.status_code == 404:
        raise UpdateUnavailable(f"Geen updategegevens: {repo} is privé of heeft nog geen release.")
    if resp.status_code in (403, 429):
        raise UpdateUnavailable("GitHub beperkt tijdelijk het aantal aanvragen; probeer later opnieuw.")
    if resp.status_code != 200:
        raise UpdateUnavailable(f"GitHub antwoordde met fout {resp.status_code}.")
    return parse_release(resp.json(), asset_keyword())


def check_for_update(current: Optional[str] = None, repo: Optional[str] = None) -> Optional[Dict]:
    """The latest release if it is newer than this build, else None."""
    rel = fetch_latest(repo)
    return rel if is_newer(rel["tag"], current or get_version()) else None
