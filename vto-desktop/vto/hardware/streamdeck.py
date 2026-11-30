"""Elgato Stream Deck jog wheel -> frame scrubbing.

Uses the python-elgato-streamdeck library (USB HID). Stream Deck Plus exposes rotary
dials; turning a dial emits a +/- delta that the review view uses to step frames. If the
library or a device is missing, start() reports it via the `status` signal and the app
keeps working without the jog wheel.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal


class StreamDeckJog(QObject):
    jog = Signal(int)        # +n / -n frames to scrub
    pressed = Signal(int)    # dial/key index pressed
    status = Signal(str)
    connected = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._deck = None

    def start(self) -> bool:
        try:
            from StreamDeck.DeviceManager import DeviceManager  # lazy
        except Exception:
            self.status.emit("Stream Deck library not installed.")
            self.connected.emit(False)
            return False

        try:
            decks = DeviceManager().enumerate()
        except Exception as exc:  # noqa: BLE001
            self.status.emit(f"Stream Deck access error: {exc}")
            self.connected.emit(False)
            return False

        if not decks:
            self.status.emit("No Stream Deck found.")
            self.connected.emit(False)
            return False

        deck = decks[0]
        try:
            deck.open()
            deck.reset()
        except Exception as exc:  # noqa: BLE001
            self.status.emit(f"Could not open Stream Deck: {exc}")
            self.connected.emit(False)
            return False

        self._deck = deck
        self._attach_callbacks(deck)
        self.status.emit(f"Stream Deck connected: {deck.deck_type()}")
        self.connected.emit(True)
        return True

    def _attach_callbacks(self, deck) -> None:
        # Rotary dials (Stream Deck Plus). value is the rotation delta per event.
        def _on_dial(_deck, dial, event, value):
            try:
                name = getattr(event, "name", str(event)).upper()
            except Exception:
                name = str(event).upper()
            if "TURN" in name:
                self.jog.emit(int(value))
            elif "PUSH" in name and value:
                self.pressed.emit(int(dial))

        if hasattr(deck, "set_dial_callback"):
            try:
                deck.set_dial_callback(_on_dial)
            except Exception:
                pass

        # Fallback: use the first two keys as step back / forward on decks without dials.
        def _on_key(_deck, key, state):
            if state:
                self.jog.emit(-1 if key == 0 else 1)

        try:
            deck.set_key_callback(_on_key)
        except Exception:
            pass

    def stop(self) -> None:
        if self._deck is not None:
            try:
                self._deck.reset()
                self._deck.close()
            except Exception:
                pass
            self._deck = None
            self.connected.emit(False)
