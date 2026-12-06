"""All keyboard shortcuts and mouse functions: one list for the keys and the 'Shortcuts' tab.

KEYS holds the defaults; the operator can change every key in Instellingen -> Shortcuts
(config 'shortcuts' = {action: key}, "" = no key)."""
from __future__ import annotations

# (key, action, description, where)
KEYS = [
    ("Space", "play_pause", "Afspelen / pauzeren", "Review"),
    ("Left", "step_back", "1 frame terug", "Review"),
    ("Right", "step_fwd", "1 frame vooruit", "Review"),
    ("Shift+Left", "step_back10", "10 frames terug", "Review"),
    ("Shift+Right", "step_fwd10", "10 frames vooruit", "Review"),
    ("I", "interp_toggle", "Frame Interpolation: native \u2194 laatst gekozen", "Review"),
    ("Home", "first_frame", "Naar het eerste frame", "Review"),
    ("End", "last_frame", "Naar het laatste frame", "Review"),
    ("Up", "speed_up", "Slow-motion sneller (+0.1x)", "Review"),
    ("Down", "speed_down", "Slow-motion trager (−0.1x)", "Review"),
    ("R", "record", "Opname starten (REC)", "Live"),
    ("L", "toggle_review", "Wisselen tussen Live en Review", "Overal"),
    ("M", "measure", "Meten aan/uit", "Overal"),
    ("A", "auto_measure", "Auto-meten", "Overal"),
    ("E", "empty_frame", "Huidig beeld als leeg beeld", "Overal"),
    ("Esc", "remove_measurement", "Meting verwijderen", "Overal"),
    ("Alt+Left", "nudge_left", "Meetpunt (of gekozen referentiepunt) 1 pixel naar links", "Meting"),
    ("Alt+Right", "nudge_right", "Meetpunt (of gekozen referentiepunt) 1 pixel naar rechts", "Meting"),
    ("Alt+Up", "nudge_up", "Meetpunt (of gekozen referentiepunt) 1 pixel omhoog", "Meting"),
    ("Alt+Down", "nudge_down", "Meetpunt (of gekozen referentiepunt) 1 pixel omlaag", "Meting"),
    ("G", "valid", "Uitslag: Geldig", "Review"),
    ("X", "foul", "Uitslag: Overtreding", "Review"),
    ("N", "next_athlete", "Volgende atleet (startlijst)", "Overal"),
    ("P", "photo_view", "Foto opslaan zoals getoond", "Overal"),
    ("Shift+P", "photo_full", "Foto opslaan van het volledige beeld", "Overal"),
    ("F", "reset_zoom", "Zoom terug naar passend", "Overal"),
    ("O", "overlay", "Overlay aan/uit \u00b7 op een tussenbeeld: naar het dichtstbijzijnde originele beeld", "Overal"),
    ("Shift+Up", "roi_up10", "Opnamekader: geselecteerde rand 10 px omhoog", "Kader aanpassen"),
    ("Shift+Down", "roi_down10", "Opnamekader: geselecteerde rand 10 px omlaag", "Kader aanpassen"),
    ("F11", "", "Volgorde-scherm: volledig scherm aan/uit", "Volgorde-scherm"),
]

# (gesture, description, where)
MOUSE = [
    ("Scrollwiel", "1 frame vooruit / terug (in het beeld en op de framebalk)", "Review"),
    ("Ctrl + scrollwiel (Mac: \u2318)", "In- en uitzoomen rond de muis", "Overal"),
    ("Ctrl + slepen (Mac: \u2318)", "Inzoomen op een rechthoek", "Overal"),
    ("Slepen", "Beeld verschuiven als je ingezoomd bent", "Overal"),
    ("Dubbelklik", "Zoom terug naar passend", "Overal"),
    ("Klik", "Nieuwe meting tot de nullijn", "Meten"),
    ("Shift + klik", "Meetpunt verplaatsen", "Overal"),
    ("Alt + klik op punt", "Referentiepunt kiezen om met Alt + pijltjes bij te stellen", "Live"),
    ("Klik", "Referentiepunt 1–4 zetten", "Reference \u2192 Set / Recall"),
    ("Framebalk slepen of klikken", "Naar een frame springen", "Review"),
    ("Dubbelklik", "Volledig scherm aan/uit", "Volgorde-scherm"),
    ("Stream Deck-draaiknop", "Frame per frame vooruit / terug", "Review"),
]


STANDARD = "Standaard"           # built-in profile, cannot be changed
MIGRATED = "Mijn toetsen"        # keys changed in 0.3.9 become this profile

DEFAULTS = {action: key for key, action, _d, _w in KEYS if action}


def effective(custom) -> dict:
    """{action: key} with the operator's changes; unknown actions are ignored."""
    keys = dict(DEFAULTS)
    for action, key in (custom or {}).items():
        if action in keys and isinstance(key, str):
            keys[action] = key
    return keys


def normal(key: str) -> str:
    """One spelling per key (so 'alt+left' and 'Alt+Left' are the same)."""
    from PySide6.QtGui import QKeySequence

    return QKeySequence(key).toString() if key else ""


def duplicates(keys: dict) -> dict:
    """{key: [actions]} for keys used by more than one action."""
    seen = {}
    for action, key in keys.items():
        if key:
            seen.setdefault(normal(key), []).append(action)
    return {k: a for k, a in seen.items() if len(a) > 1}
