"""Write the 'Wat is er nieuw' text for a GitHub Release.

Source, in order: the '## <version>' section of CHANGES.md, the '## Unreleased' section
(only when it changed since the previous release), or else the commit titles since the
previous tag. Usage: python tools/release_notes.py 1.2.3 > notes.md
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from typing import List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
CHANGES = os.path.join(HERE, "..", "CHANGES.md")
CHANGES_IN_GIT = "vto-desktop/CHANGES.md"
MAX_ITEMS = 10
SKIP = re.compile(r"^(auto-generated changes|checkpoint|merge |bump |initial commit|wip\b|update \S+\.md$)", re.I)


def section(text: str, title: str) -> str:
    """Body of '## <title>' up to the next '## ' heading (empty if absent)."""
    m = re.search(rf"^##\s+v?{re.escape(title)}\s*$(.*?)(?=^##\s|\Z)", text, re.M | re.S | re.I)
    return m.group(1).strip() if m else ""


def clean_subject(subject: str) -> str:
    s = re.sub(r"^[#\s]+", "", subject).strip()
    s = re.sub(r"\*\*(.*?)\*\*", r"\1", s)
    s = re.sub(r"\s+", " ", s)
    s = re.split(r"(?<=[.!?])\s", s)[0]
    return s[:117] + "…" if len(s) > 120 else s


def commit_items(subjects: List[str]) -> List[str]:
    out: List[str] = []
    for subj in subjects:
        s = clean_subject(subj)
        if s and not SKIP.match(s) and s not in out:
            out.append(s)
    return out[:MAX_ITEMS]


def build_notes(version: str, changes: str, prev_changes: Optional[str], subjects: List[str],
                prev_tag: str = "") -> str:
    body = section(changes, version)
    if not body:
        unreleased = section(changes, "Unreleased")
        if unreleased and unreleased != section(prev_changes or "", "Unreleased"):
            body = unreleased
    if not body:
        items = commit_items(subjects)
        body = "\n".join(f"- {i}" for i in items) if items else "- Kleine verbeteringen en onderhoud."
    since = f" (sinds {prev_tag})" if prev_tag else ""
    return f"## Wat is er nieuw in VTO {version}{since}\n\n{body}\n"


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return ""


def main(version: str) -> str:
    prev_tag = next((t for t in _git("tag", "--list", "v*.*.*", "--sort=-v:refname").split()
                     if t.lstrip("v") != version), "")
    rng = f"{prev_tag}..HEAD" if prev_tag else "HEAD"
    subjects = [s for s in _git("log", "--no-merges", "--format=%s", rng).splitlines() if s.strip()]
    with open(CHANGES, encoding="utf-8") as fh:
        changes = fh.read()
    prev_changes = _git("show", f"{prev_tag}:{CHANGES_IN_GIT}") if prev_tag else ""
    return build_notes(version, changes, prev_changes, subjects, prev_tag)


if __name__ == "__main__":
    sys.stdout.write(main(sys.argv[1].lstrip("v")))
