# VTO — Video Take-Off

A native desktop app to judge the take-off in **long jump** and **triple jump**. It shows a
live video feed, lets you draw a re-callable reference (a red **null line** + a **20 cm**
scale), measures distance to the null line, records a short clip around the take-off
(**3 s before + 5 s after**), and reviews it **frame-by-frame** and in **slow motion**, with
a **Stream Deck** jog wheel and **ZowieCam** control.

Built **macOS-first** (so you can test it locally). The application code is cross-platform;
only packaging differs for Windows (Phase 2).

> **Where this came from:** this repository is source code generated on Emergent. Emergent
> does not run, preview or package desktop apps, and the hardware paths (capture device,
> RTSP/NDI, Stream Deck, ZowieCam) cannot be tested there. You build and verify it on your
> Mac using the steps below. Only the pure logic is covered by automated tests.

---

## Features (Phase 1)

- **Live video input** — pick the source in-app:
  - USB / **HDMI capture device** (a capture card appears as a camera)
  - **RTSP** stream URL
  - **NDI (HX)** source (via the NDI runtime)
- **Re-callable 4-point reference** — set it any time, even after the camera moves:
  - points **1 & 2** → the **null (take-off) line**, drawn as a fixed **red line**
  - points **3 & 4** → a **20 cm** reference → image scale (cm per pixel)
  - clear / re-set live or during review
- **Distance measurement** to the null line, with an on-image readout in cm
- **REC** — one press captures **3 s before + 5 s after** (8 s total) from a continuous buffer
- **Auto-saved clips** — to a folder you choose, named `PREFIX_001.mp4`, `PREFIX_002.mp4`, …
- **Review** — same red null line overlaid, plus:
  - frame-by-frame forward / back (buttons, arrow keys, or Stream Deck jog)
  - adjustable slow-motion **0.1x → 1x**
- **Overlay** — tint the area **in front of** OR **behind** the null line (colour + opacity
  adjustable; only one side at a time, or none; "Flip side" if it lands the wrong way)
- **ZowieCam control bar** — shutter, gain, exposure, white balance, gamma, noise reduction
  over VISCA-over-IP / HTTP, with a configurable camera address
- **Local settings** — source, camera address, save folder, prefix, sequence, reference
  points and overlay presets persist in a local JSON file

---

## Requirements

- macOS 12+ (Apple Silicon or Intel), **Python 3.11**
- For NDI: the **NDI runtime** installed (e.g. NDI Tools) or `libndi.dylib` alongside the app
- For the jog wheel: an **Elgato Stream Deck** (Stream Deck **Plus** has the rotary dials) and
  `hidapi` (installed via `requirements.txt`; on macOS also `brew install hidapi` if needed)

---

## Run from source (fastest way to test)

```bash
cd vto-desktop
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

On first launch macOS will ask for permissions — grant them under
**System Settings → Privacy & Security**:
- **Camera** (capture device / HDMI)
- **Local Network** (RTSP, NDI, ZowieCam)
- **Input Monitoring** (Stream Deck)

### Quick start in the app
1. Pick a **Source** (Capture Device # / RTSP URL / NDI) → **Start**.
2. **Reference → Set / Recall**, then click the 4 points: null line first, then the 20 cm
   reference. The red line stays on screen.
3. **Save → Choose folder…** and set a name prefix once.
4. Press **REC** at the take-off → the 8 s clip saves and opens in **Review**.
5. Step frame-by-frame / scrub with the Stream Deck, set slow-motion, toggle the overlay,
   and **Measure** distance to the null line.
6. **Back to Live** for the next jump.

---

## Build a double-clickable app (VTO.app + VTO.dmg)

### Locally on a Mac
```bash
cd vto-desktop
source .venv/bin/activate
pip install pyinstaller
brew install create-dmg      # optional, nicer DMG
./build_dmg.sh               # -> vto-desktop/VTO.dmg
```
The build is **unsigned** (fine for personal use). First launch: right-click **VTO.app → Open**,
or `xattr -dr com.apple.quarantine "/Applications/VTO.app"`. Code signing / notarization is
only needed for wider distribution.

### In the cloud (no Mac needed to build)
Push this repo to GitHub. The workflow `.github/workflows/build-macos.yml` (in the **repo
root**) runs the tests and builds **two native versions in parallel**:

| Mac | Runner | Artifact |
|-----|--------|----------|
| **Intel** (older Macs) | `macos-13` | `VTO-macOS-Intel` → `VTO-Intel.dmg` |
| **Apple Silicon** (M1/M2/M3/M4) | `macos-14` | `VTO-macOS-AppleSilicon` → `VTO-AppleSilicon.dmg` |

Open the workflow run's **Artifacts** and download the one matching your Mac. Each runs
**natively** (no Rosetta). The two are built on separate Intel / Apple Silicon runners rather
than as one universal binary, which is more reliable with these video libraries.

> If an app shows "not supported", you downloaded the wrong architecture — grab the other one.
> (The unsigned-app warning is different; see "First launch" above.)

---

## Tests (logic only, headless)

```bash
cd vto-desktop
./run_tests.sh        # or: python -m unittest discover -s tests -v
```
These cover geometry, the reference model, clip naming, config persistence and the overlay
compositing. UI, video I/O and hardware are verified by you on the Mac.

---

## Project layout

```
vto-desktop/
├── main.py                     # entry point
├── requirements.txt
├── vto.spec                    # PyInstaller spec (.app / .exe)
├── build_dmg.sh                # macOS .app + .dmg build
├── run_tests.sh
├── .github/workflows/build-macos.yml
└── vto/
    ├── config.py               # local JSON settings
    ├── core/                   # pure logic (tested): geometry, reference, naming, overlay
    ├── video/                  # sources (device/RTSP/NDI), threaded capture+buffer, recorder
    ├── hardware/               # ZowieCam (VISCA/HTTP), Stream Deck jog wheel
    └── ui/                     # PySide6 widgets + dark studio theme
```

---

## Hardware notes (verify on real gear)

- **ZowieCam**: commands use the common VISCA-over-IP convention. Firmware differs between
  models — if a control has no effect, adjust the opcodes/ranges in
  `vto/hardware/zowiecam.py`, or configure an HTTP base URL. Gamma has no universal VISCA
  opcode and prefers HTTP.
- **Stream Deck**: dial turns map to frame scrubbing. On a deck without dials, the first two
  keys act as step back / forward. See `vto/hardware/streamdeck.py`.
- **NDI**: distributing the NDI runtime is subject to NewTek/NDI licensing.

## Roadmap
- **Phase 2 — Windows**: PyInstaller EXE + Inno Setup installer, Windows NDI runtime, Windows
  CI workflow.
- **Phase 3**: sessions/athletes, clip browsing, export/sharing, multi-camera.
