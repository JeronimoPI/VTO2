"""Optional AI shoe-tip detection with Google Gemini (user's own API key).

A crop around the plank is sent with the null line (red) and board line (orange) drawn
in, and Gemini returns the shoe tip as a [y, x] point normalised to 0-1000.
Needs internet; each request is billed to the user's Google account.
"""
from __future__ import annotations

import base64
from typing import Optional, Tuple

import numpy as np

from ..core.autodetect import roi_bbox
from ..core.geometry import clip_segment_to_rect
from ..core.reference import Reference

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-3-flash-preview"

PROMPT = (
    "This is a frame from a long jump / triple jump take-off. The RED line is the take-off "
    "(foul) line. The ORANGE line marks the take-off board, 20 cm before the red line. "
    "Find the shoe of the athlete's take-off foot on or near the board. Return the single "
    "point of that shoe that lies furthest toward the side of the red line AWAY from the "
    "orange line (the sand side) - usually the toe tip. Respond only with JSON: "
    '{"found": true/false, "point": [y, x]} with y and x normalised to 0-1000 of this image.'
)


def build_request(jpeg_bytes: bytes) -> dict:
    return {
        "contents": [{
            "parts": [
                {"inline_data": {"mime_type": "image/jpeg",
                                 "data": base64.b64encode(jpeg_bytes).decode("ascii")}},
                {"text": PROMPT},
            ],
        }],
        "generationConfig": {
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "found": {"type": "BOOLEAN"},
                    "point": {"type": "ARRAY", "items": {"type": "INTEGER"}},
                },
                "required": ["found"],
            },
        },
    }


def parse_response(data: dict) -> Optional[Tuple[float, float]]:
    """Return the (y, x) 0-1000 point from a generateContent response, or None."""
    import json

    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        obj = json.loads(text)
    except (KeyError, IndexError, TypeError, ValueError):
        raise RuntimeError("Onverwacht antwoord van Gemini.")
    point = obj.get("point") or []
    if not obj.get("found") or len(point) != 2:
        return None
    y, x = float(point[0]), float(point[1])
    return max(0.0, min(y, 1000.0)), max(0.0, min(x, 1000.0))


def _annotated_crop(frame: np.ndarray, ref: Reference):
    import cv2

    x0, y0, x1, y1 = roi_bbox(frame.shape, ref)
    crop = np.ascontiguousarray(frame[y0:y1, x0:x1]).copy()
    h, w = crop.shape[:2]
    seg = clip_segment_to_rect(ref.null_line(), frame.shape[1], frame.shape[0])
    if seg:
        a = (int(seg[0][0] - x0), int(seg[0][1] - y0))
        b = (int(seg[1][0] - x0), int(seg[1][1] - y0))
        cv2.line(crop, a, b, (45, 45, 255), 2)
    p3, p4 = ref.points[3], ref.points[4]
    cv2.line(crop, (int(p3[0] - x0), int(p3[1] - y0)), (int(p4[0] - x0), int(p4[1] - y0)),
             (53, 107, 255), 2)
    scale = min(1.0, 1280.0 / max(w, h))
    if scale < 1.0:
        crop = cv2.resize(crop, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise RuntimeError("Kon het beeld niet comprimeren.")
    return buf.tobytes(), (x0, y0, x1 - x0, y1 - y0)


def locate_shoe_tip(frame: np.ndarray, ref: Reference, api_key: str,
                    model: str = DEFAULT_MODEL, timeout: float = 45.0) -> Optional[Tuple[float, float]]:
    import requests

    if not api_key:
        raise RuntimeError("Vul eerst je Gemini API-sleutel in bij Meetinstellingen.")
    if not ref.is_complete():
        raise RuntimeError("Zet eerst de volledige referentie (4 punten).")
    jpeg, (cx, cy, cw, ch) = _annotated_crop(frame, ref)
    try:
        resp = requests.post(
            GEMINI_URL.format(model=model or DEFAULT_MODEL),
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=build_request(jpeg), timeout=timeout,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Geen verbinding met Gemini: {exc}")
    if resp.status_code != 200:
        try:
            msg = resp.json().get("error", {}).get("message", resp.text[:200])
        except ValueError:
            msg = resp.text[:200]
        raise RuntimeError(f"Gemini-fout {resp.status_code}: {msg}")
    pt = parse_response(resp.json())
    if pt is None:
        return None
    y, x = pt
    return cx + x / 1000.0 * cw, cy + y / 1000.0 * ch
