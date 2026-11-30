# VTO — Video Take-Off (desktop app)

This repository contains **VTO**, a native **macOS-first** desktop application (Python +
PySide6 + OpenCV) for judging the take-off in long jump and triple jump: live video,
a re-callable red null line + 20 cm scale, distance measurement, an 8-second record
(3 s before + 5 s after), and frame-by-frame / slow-motion review with Stream Deck and
ZowieCam control.

➡️ **The app and all instructions live in [`vto-desktop/`](vto-desktop/).**
See [`vto-desktop/README.md`](vto-desktop/README.md) to run from source, build `VTO.app`/`VTO.dmg`,
or let GitHub Actions build the DMG for you.

> Note: this is source-code generation. It is built and verified on a Mac — it is not run or
> packaged inside Emergent. The `backend/` and `frontend/` folders are unused template
> scaffolding and can be ignored or deleted.
