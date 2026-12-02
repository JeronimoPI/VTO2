"""Local persistent settings stored as a single JSON file.

Keeps: selected source, ZowieCam address, save folder, name prefix, sequence counter,
reference points and overlay presets. No cloud, no account. Located under the platform's
application-support directory, or an explicit path (used by tests).
"""
from __future__ import annotations

import copy
import json
import os
import sys
from typing import Any

APP_DIR_NAME = "VTO"
CONFIG_FILE_NAME = "settings.json"

DEFAULTS: dict = {
    "source": {"type": "device", "index": 0, "url": "", "ndi_name": ""},
    "network_adapter": "",
    "camera": {"host": "", "port": 52381, "protocol": "visca-udp", "http_base": ""},
    "save_folder": "",
    "name_prefix": "VTO_sprong",
    "sequence": 1,
    "pre_seconds": 3.0,
    "post_seconds": 5.0,
    "reference": None,  # Reference.to_dict()
    "overlay": {
        "side": None,          # 'front' | 'behind' | None
        "color_bgr": [0, 128, 255],
        "alpha": 0.35,
    },
    "review_speed": 0.5,
    "foul_alert": True,
    "auto_measure": {
        "method": "diff",      # 'diff' (offline) | 'ai' (Gemini)
        "threshold": 35,
        "gemini_key": "",
        "gemini_model": "gemini-3-flash-preview",
        "auto_after_record": True,
    },
    "athlete_text": "",
    "updates": {"check_on_start": True, "skip_version": ""},
    "atletieknu": {
        "enabled": False,
        "country": "BE",
        "competition": None,
        "discipline": None,
        "group": None,
        "athletes": [],
    },
}


def default_config_dir() -> str:
    if sys.platform == "darwin":
        return os.path.expanduser(f"~/Library/Application Support/{APP_DIR_NAME}")
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, APP_DIR_NAME)
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, APP_DIR_NAME.lower())


class Config:
    def __init__(self, path: str | None = None):
        if path is None:
            path = os.path.join(default_config_dir(), CONFIG_FILE_NAME)
        self.path = path
        self._data = copy.deepcopy(DEFAULTS)
        self.load()

    # ---- io ------------------------------------------------------------------
    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                stored = json.load(fh)
            # Shallow-merge stored over defaults so new keys appear after upgrades.
            merged = copy.deepcopy(DEFAULTS)
            for k, v in stored.items():
                if isinstance(v, dict) and isinstance(merged.get(k), dict):
                    merged[k].update(v)
                else:
                    merged[k] = v
            self._data = merged
        except (FileNotFoundError, json.JSONDecodeError):
            self._data = copy.deepcopy(DEFAULTS)

    def save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self._data, fh, indent=2)
        os.replace(tmp, self.path)

    # ---- access --------------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value

    def update(self, key: str, **kwargs: Any) -> None:
        section = self._data.get(key)
        if not isinstance(section, dict):
            section = {}
        section.update(kwargs)
        self._data[key] = section

    @property
    def data(self) -> dict:
        return self._data
