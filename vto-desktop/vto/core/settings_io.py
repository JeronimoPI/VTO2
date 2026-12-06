"""Take shortcut profiles and line settings to another laptop: one JSON file (.vto-settings).

Hardware acceleration is left out on purpose: whether it works depends on the computer.
"""
from __future__ import annotations

import datetime
import json

from . import lines

FORMAT = "vto-settings"
VERSION = 1
LOOK_KEYS = tuple(lines.CONFIG_KEYS.values()) + ("line_render", "magnifier")


def build(config, app_version: str = "") -> dict:
    render = dict(lines.render_opts(config.get("line_render")))
    render.pop("hw_accel", None)
    look = {key: config.get(key) for key in LOOK_KEYS if key not in ("line_render",) and config.get(key) is not None}
    look["line_render"] = render
    return {"format": FORMAT, "version": VERSION, "app_version": app_version,
            "exported": datetime.datetime.now().isoformat(timespec="seconds"),
            "shortcut_profiles": config.get("shortcut_profiles") or {}, "look": look}


def write(path: str, config, app_version: str = "") -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(build(config, app_version), fh, ensure_ascii=False, indent=2)


def read(path: str) -> dict:
    """Parsed and checked file; ValueError with a readable reason when it is not a VTO settings file."""
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Het bestand kan niet gelezen worden ({exc.__class__.__name__}).") from exc
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("Dit is geen VTO-instellingenbestand.")
    try:
        version = int(data.get("version", 0))
    except (TypeError, ValueError) as exc:
        raise ValueError("Het bestand is beschadigd.") from exc
    if version > VERSION:
        raise ValueError("Dit bestand komt van een nieuwere VTO. Werk VTO eerst bij.")
    profiles = data.get("shortcut_profiles") or {}
    look = data.get("look") or {}
    if not isinstance(profiles, dict) or not isinstance(look, dict):
        raise ValueError("Het bestand is beschadigd.")
    clean = {}
    for name, keys in profiles.items():
        if isinstance(name, str) and name.strip() and isinstance(keys, dict):
            clean[name.strip()] = {a: k for a, k in keys.items() if isinstance(a, str) and isinstance(k, str)}
    kinds = {v: k for k, v in lines.CONFIG_KEYS.items()}
    checked = {}
    for key, value in look.items():                      # every value made valid BEFORE anything is saved
        if not isinstance(value, dict):
            continue
        if key in kinds:
            checked[key] = lines.line_style(kinds[key], value)
        elif key == "line_render":
            checked[key] = lines.render_opts(value)
        elif key == "magnifier":
            checked[key] = lines.magnifier_opts(value)
    return {"shortcut_profiles": clean, "look": checked}


def apply(config, data: dict, standard: str) -> str:
    """Merge into config: profiles with the same name are replaced, others kept; look replaced
    (hardware acceleration stays as it is on this computer). Returns a short summary."""
    profiles = dict(config.get("shortcut_profiles") or {})
    added = [n for n in data["shortcut_profiles"] if n not in profiles and n != standard]
    replaced = [n for n in data["shortcut_profiles"] if n in profiles and n != standard]
    for name, keys in data["shortcut_profiles"].items():
        if name != standard:
            profiles[name] = keys
    config.set("shortcut_profiles", profiles)
    active = config.get("shortcut_profile") or standard
    if active in profiles:
        config.set("shortcuts", dict(profiles[active]))
    for key, value in data["look"].items():
        if key == "line_render":
            value = {**value, "hw_accel": lines.render_opts(config.get("line_render"))["hw_accel"]}
        config.set(key, value)
    config.save()
    parts = []
    if added:
        parts.append(f"{len(added)} profiel(en) toegevoegd")
    if replaced:
        parts.append(f"{len(replaced)} bijgewerkt")
    if data["look"]:
        parts.append("lijninstellingen overgenomen")
    return ", ".join(parts) or "niets om over te nemen"
