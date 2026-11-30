# VTO — Video Take-Off (Standalone Desktop App — macOS first)

A native desktop application to judge the take-off in long jump and triple jump.
It ingests a live video feed, lets you draw a reference line, records a short clip around the take-off, and reviews it frame-by-frame and in slow motion — built first for **macOS** (so the user can test locally), then converted to Windows.

## Who it's for
- Athletics coaches and officials judging long jump and triple jump at the pit.
- Runs locally on the user's computer; no cloud, no account, no internet required for core use.

## Important: what this build is, and how it is delivered
- This is **source code generation only**. Emergent does not host or deploy desktop apps (accepted by the user), and the development environment here is a headless Linux container with **no macOS, no display, and none of the target hardware**.
- Consequence: the generated code **cannot be run, previewed, or packaged inside Emergent**, and **hardware paths (capture device, RTSP/NDI, Stream Deck, ZowieCam) cannot be tested here**. All of that is verified by the user **on their Mac** — which is the point of going macOS-first.
- Only static checks are possible in-environment (Python syntax/import checks and headless logic unit tests).
- Delivery is via **Save to GitHub** (user triggers it; requires a paid plan). There is no zip/archive download from Emergent. The user clones the repo to the Mac and runs/builds there, or lets **GitHub Actions** (macos runner) build it.
- The `.app` bundle and `.dmg` are produced **on macOS** (locally with PyInstaller + create-dmg/hdiutil, or via the included GitHub Actions workflow on a macos-latest runner).

## Framework
- **Python + PySide6** (Qt) for the UI, **OpenCV** for video capture/decoding/playback, **cyndilib** (NDI SDK binding) for NDI input, **PyInstaller** for the `.app`, **create-dmg/hdiutil** for the `.dmg`.
- The application code is cross-platform; only the packaging step differs between macOS and Windows, which keeps the later Windows conversion straightforward.
- Rationale: OpenCV opens capture devices (AVFoundation on macOS) and RTSP URLs directly on the local machine; the ZowieCam HTTP/VISCA API and Stream Deck USB HID are reachable locally. Self-contained, no Node/Rust toolchain.

## Core features and experience
- **Live video input** (source selectable in-app):
  - USB/HDMI capture device (shows up as a camera).
  - RTSP stream URL.
  - **NDI HX source** (via the bundled NDI runtime).
- **4-point reference frame** — **always re-callable**: you can re-open and re-set the four points at any time (e.g. after the camera has moved), without restarting the app.
  - Points 1 & 2 = the **null line** (take-off line). A **red line** is drawn and stays fixed on top of the image.
  - Points 3 & 4 = a **20 cm reference** distance, giving the image scale (cm per pixel).
  - Points can be re-set or cleared at any moment, live or during review.
- **Distance measurement**: measure distances relative to the null line using the 20 cm scale, with a live **on-image readout** (in cm).
- **Record (REC)**: one button captures a clip from **3 seconds before** to **5 seconds after** the press (a continuous in-memory buffer holds the pre-roll). Total 8 seconds.
- **Save to a local folder**: clips are written to a folder chosen in the app, each with a fixed name prefix plus an auto-incrementing **sequence number** (e.g. `VTO_sprong_001.mp4`).
- **Review**: the clip opens with the same red null line overlaid, and:
  - **Frame-by-frame** forward/back (buttons + keyboard).
  - **Adjustable slow-motion** from 0.1x to 1x.
  - **Elgato Stream Deck jog wheel** to scrub through frames (USB HID).
- **Overlay around the null line**: the area **in front of** the null line can get a colored, semi-transparent overlay (color + transparency adjustable). The area **behind** the null line can get the same. Only one overlay is visible at a time — front, behind, or none; never both.
- **ZowieCam control bar** (buttons above the image): shutter speed, gain, exposure, white balance, gamma, noise reduction — sent to the camera over its local HTTP/VISCA API with a configurable camera address.
- **Local data storage**: settings (camera address, save folder, name prefix, sequence counter, reference points, overlay presets) kept in a local config/SQLite file.
- **Build & packaging**: `requirements.txt`, PyInstaller spec, `.dmg` build script, a GitHub Actions (macos-latest) workflow that produces the `.app` + `.dmg`, and written build/run instructions.

## User flow
1. User launches VTO on the Mac and selects the video source (capture device, RTSP URL, or NDI HX) → live image appears.
2. User clicks the 4 reference points: first the null line (red line stays), then the 20 cm reference. These can be re-called and re-set at any time if the camera moves.
3. User picks the save folder and a name prefix once.
4. At the right moment, user presses REC → the clip (3s before + 5s after) is recorded and saved with the next sequence number.
5. The clip opens in review with the same null line. User steps frame-by-frame or scrubs with the Stream Deck, adjusts slow-motion, measures distance to the null line, and toggles the overlay in front of or behind the null line.
6. User adjusts ZowieCam settings from the top control bar as needed.
7. User returns to live and repeats for the next jump.

## UI/UX feel
- Dark, calm "broadcast/studio" look so the image gets all the attention.
- Large central video area; the ZowieCam control bar as a button row on top; record and review controls (REC, transport, slow-motion, frame stepping, overlay settings, distance readout) below the image.
- Clear red null line; overlays subtle and adjustable so they don't obscure the judgement.

## Implementation phases

### Phase 1 — MVP for macOS (built now)
- Runnable PySide6 project skeleton that launches on macOS.
- Live video from USB/HDMI capture device, RTSP URL, and **NDI HX** (with the NDI runtime bundled).
- **4-point reference, always re-callable**: persistent red null line + 20 cm reference with scale calculation; re-set/clear at any time, live or during review.
- **Distance measurement** relative to the null line using the 20 cm scale, with on-image readout.
- REC with continuous buffer (3s before + 5s after); save to chosen folder with prefix + sequence number.
- Review with frame-by-frame and adjustable slow-motion (0.1x–1x), same null line overlaid.
- **Elgato Stream Deck jog wheel** for frame scrubbing (USB HID).
- Overlay in front of OR behind the null line (color + transparency), one at a time or none.
- **ZowieCam control bar**: shutter, gain, exposure, white balance, gamma, noise reduction over HTTP/VISCA, configurable camera address.
- Local settings storage.
- macOS build pipeline: `requirements.txt`, PyInstaller spec, `.dmg` build script, GitHub Actions (macos) workflow, and build/run instructions.

### Phase 2 — Windows conversion
- Package the same codebase for Windows: PyInstaller EXE + Inno Setup installer, Windows NDI runtime, Windows GitHub Actions workflow, and Windows build/run instructions.
- Smooth out any platform-specific paths/permissions found during macOS testing.

### Phase 3 — Management & extensions
- Sessions/athletes management and clip browsing per session.
- Export and sharing of clips.
- Multiple cameras/angles and additional analysis tools.

## Assumptions
- The deliverable is **source code**, verified by the user **on macOS first**; it is **not run, compiled, or hardware-tested inside Emergent**.
- Phase 1 target is **macOS** (recent macOS on Apple Silicon assumed; Intel can be added). Windows is Phase 2.
- Framework is **Python + PySide6 + OpenCV + cyndilib (NDI)**, packaged with **PyInstaller** and a `.dmg` script.
- Delivery is through **Save to GitHub** (user-triggered, paid plan); no zip download exists. GitHub Actions is provided as the cloud build path.
- NDI input uses the **NDI SDK runtime** (macOS `libndi.dylib`) bundled with the app; the user must comply with NewTek/NDI licensing when distributing.
- The macOS app needs system permissions the user grants on first run: Camera, Local Network (for RTSP/NDI/ZowieCam), and Input Monitoring (for the Stream Deck). For personal testing an unsigned build is fine (Gatekeeper override); code signing/notarization is only needed for wider distribution.
- The jog wheel is an **Elgato Stream Deck** (USB HID via a Python HID library); Loupedeck is out of scope.
- The clip is **8 seconds** (3 before + 5 after), saved as a standard video file (e.g. MP4/MOV). The null line and overlays are rendered live during review, not burned into the file.
- The name prefix is configurable (e.g. `VTO_sprong_001`, incrementing); folder and prefix are chosen once and remembered locally.
- Because no in-environment testing is possible, the full feature set (including NDI, Stream Deck, and ZowieCam) is delivered as source and verified on the Mac; expect to iterate on the hardware paths once you run it.
