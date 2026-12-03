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

- **Live video input** — chosen in the **Settings → Network & source** window:
  - **Network card** — pick the adapter used for NDI discovery (default: *Automatisch
    (alle netwerken)*), handy when the Mac has several connections
  - USB / **HDMI capture device** (a capture card appears as a camera)
  - **RTSP** stream URL (entered manually)
  - **NDI (HX)** source (via the NDI runtime) with a **Vernieuwen** (refresh) button
  - the main screen keeps a compact bar: the active source, **Start/Stop** and **Instellingen**
- **Re-callable 4-point reference** — set it any time, even after the camera moves:
  - points **1 & 2** → the outer ends of the **null (take-off) line** (the plank, ~1.20 m),
    drawn as a fixed **red line**
  - points **3 & 4** → the outer ends of the **take-off board**, which sits **20 cm in front**
    of the null line; the perpendicular gap between the two lines = 20 cm → image scale
  - clear / re-set live or during review via the **Reference ▾** button: a popup with
    **Set / Recall** and **Clear**, each asking *"Weet je het zeker?"* (**Ja / Nee**)
- **Distance measurement** to the null line (perpendicular), with an on-image readout in cm:
  clicking on the board line reads **20 cm**, on the null line **0 cm**. In **Measure** mode
  every click is a new measurement; **Esc** removes the measurement (also from the jump result)
- **Zoom (viewing aid, live & review)** — **Ctrl + scroll wheel** zooms at the cursor,
  **Ctrl + drag** zooms into a box, **drag** pans when zoomed, **double-click** resets to fit.
  The null line and reference lines zoom with the image; the stored clip and reference points
  are never changed.
- **REC** — one press captures **3 s before + 5 s after** (8 s total) from a continuous buffer
- **Foul alert ("Overtreding melden")** — when on, a measurement past the null line on the
  sand side (away from the board) turns red with **OVERTREDING**. On/off is remembered
  (now in **Meetinstellingen**).
- **Auto-meten** — VTO proposes the front tip of the shoe in the current frame, shown as
  *(voorstel)*. **Shift + click** moves the point (outside Measure mode too). Auto-meten and
  Leeg beeld always answer with a balloon at the button (e.g. "klik eerst op Leeg beeld");
  a set empty frame shows as **Leeg beeld ✓**. Method chosen in **Meetinstellingen**:
  - *Vergelijken met leeg beeld* (default, offline, free): compares with an empty frame —
    the clip's first (pre-roll) frame, or one you set with **Leeg beeld**; adjustable threshold.
  - *AI-beeldherkenning (Gemini)*: sends a crop around the plank to Google Gemini
    (`gemini-3-flash-preview`) with **your own API key** (aistudio.google.com); needs internet
    and is billed to your Google account. The key is stored only in the local settings file.
- **Windows**: network-card choice, NDI per adapter and camera search work the same; the
  installer adds a Windows Firewall rule for VTO so discovery replies get through.
- **Auto-meten na opname** (on by default, *Meetinstellingen*): after each REC, VTO scans the
  clip (frame 0 = empty frame), picks the take-off frame (the planted foot: the longest run of
  still frames near the line, frontmost tip) and places the measurement as *(voorstel)*.
  With the AI method the frame is chosen offline and the tip is measured by Gemini.
- **Live sensitivity preview** in *Meetinstellingen*: red = pixels seen as shoe/athlete,
  green cross = found tip; updates while you drag the threshold.
- **Athlete per jump**: *ATLEET* field on the main screen (type a name or bib), or with the
  **Atletiek.nu** link (*Wedstrijd*): country → competition → **event from the time schedule**
  (search by start time and event name, e.g. `14:30 verspringen`; *Alleen springnummers* on
  by default) → start list → athletes, then pick from the list (search by name or bib).
  Competitions without a published schedule fall back to discipline + group.
- **Start-list order**: with a loaded start list the athlete field shows `1. 5415 – Name` and
  **RONDE n**. After **Geldig** or **Overtreding** on the jump just recorded for the athlete
  in the field, VTO moves to the next athlete; after the last one back to the first, next
  round. Choosing another athlete continues the order from there; correcting an older jump
  does not move on. Position and round are remembered.
- **Live uitslagen** (button in the top bar, remembered): side panel next to the video with,
  per athlete of the running event in start-list order, the **best valid take-off** (smallest
  distance to the null line, cm) and the number of **fouls (X)**; the athlete who is up is
  highlighted. Without Atletiek.nu it shows today's manually entered jumps. Uses the public pages of the Atletiek.nu
  app (no official API) — if they change, typing a name keeps working.
- **Uitslag per sprong**: every clip is stored as a jump (local `results.db`): athlete,
  distance and VTO's verdict (valid/foul from the measurement). The *UITSLAG* bar in review
  lets the official overrule it (**Geldig / Overtreding** + reason: afzet, landing,
  uitstappen, tijd, andere); the overrule is kept when you re-measure.
- **Uitslagen** window: jumps per athlete with a summary, double-click opens the clip, and
  **Exporteren naar Excel** (`.xlsx`: sheet *Sprongen* + *Overzicht per atleet*).
- **Photo** — *Zoals getoond* (exactly what's on screen, incl. zoom) or *Volledig beeld*
  (full frame at source resolution with lines + measurement). Saved as PNG in
  `<clip folder>/Pictures/`, e.g. `VTO_sprong_003_foto_01.png` (or `VTO_sprong_live_foto_01.png`).
- **Network card for NDI** — VTO writes its own `ndi-config.v1.json` (NDI_CONFIG_DIR) so NDI
  discovers and receives **only via the chosen adapter**; changing it asks to restart VTO.
- **Camera search** — *Zoeken* in the Cam Control bar finds cameras via VISCA-over-IP
  (UDP 52380) and ONVIF WS-Discovery on the chosen adapter; pick one from the list and it
  fills in the address and connects.
- **Auto-saved clips** — to a folder you choose, named `PREFIX_001.mp4`, `PREFIX_002.mp4`, …
  The clip's frame rate is measured from the real capture times (sources such as RTSP often
  report nonsense like 90000 fps). If no MP4 encoder opens, VTO falls back to `.avi` (MJPG);
  a missing or read-only folder gives a clear message (macOS: *Privacy en beveiliging →
  Bestanden en mappen → VTO*).
- **Review** — same red null line overlaid, plus:
  - frame-by-frame forward / back (buttons, arrow keys, **mouse wheel**, or Stream Deck jog)
  - adjustable slow-motion **0.1x → 1x**
- **Capture mode** — capture cards open in their default mode (often 30 fps or less) unless
  asked, so VTO always requests format (MJPG recommended for high fps), resolution and frame
  rate — default **1920×1080 @ 120 fps** — via DirectShow (Windows, MSMF fallback), AVFoundation
  (macOS) or V4L2. Choose them in *Instellingen → Netwerk & bron*, with the RAM a recording
  needs (1080p120 × 8 s ≈ 6 GB). The real delivered fps is shown next to the source every second.
  All frames are captured; the live view is limited to 60 fps so painting can't slow reading.
- **Volgorde-scherm best jump** — under each name: *Beste geldige afzet: x.x cm* or *Nog geen
  geldige sprong* (running event).
- **Foul rule** — a foul only when the point is on the sand side *and* the shown value (0.1 cm)
  is below zero: `0.0 cm` is valid, `OVERTREDING −0.1 cm` is the smallest foul.
- **App icon** — `assets/vto.icns` (macOS bundle), `assets/vto.ico` (Windows exe + installer) and
  `assets/vto_icon.png` (window/taskbar icon at runtime), made from `assets/vto_icon_source.png`.
- **Reference in every saved clip** — the null line (red), the dashed 20 cm line and the
  numbered points 1–4 are burned into each recording (drawn off the capture loop, so the live
  image keeps running). An untouched copy is saved in the subfolder **`Origineel/`** with the
  same name: VTO reviews, measures and auto-detects on that copy (a burned line would hide the
  shoe exactly at the null line and turn a foul into "geldig"), with the overlay drawn live on top.
  Clips without a raw copy (older recordings) still open. Disk use per jump doubles.
- **Keyboard & mouse** — every shortcut and mouse function is listed in **Instellingen → Shortcuts**
  (`vto/ui/shortcuts.py` is the single source for the keys and that tab). Review: Space play/pause,
  ←/→ one frame, Shift+←/→ ten frames, Home/End, ↑/↓ slow-motion; R REC, L Live/Review, M measure,
  A auto-meten, E leeg beeld, Esc remove measurement, G Geldig, X Overtreding, N next athlete,
  P / Shift+P photo, F reset zoom, O overlay. Keys are ignored while typing in a text field.
  The frame bar follows click, drag, scroll wheel and arrow keys, and the image moves with it.
- **Volgende atleet ▶** — in the result bar next to the foul reason: one step on the start list
  (also key N); a later verdict on the same jump does not skip another athlete.
- **Volgorde-scherm result** — after Geldig/Overtreding a green/red banner shows the athlete's
  result (e.g. `5415 – Rachel Baffour — GELDIG · 4.2 cm`) for 6 seconds.
- **Overlay** — the **OVERLAY** button switches it on/off; tint the area **in front of** OR
  **behind** the null line (colour + opacity adjustable; "Flip side" if it lands the wrong way)
- **Cam Control bar** (collapsed by default — click **▼ CAM CONTROL** to open) — shutter, gain, exposure, white balance, gamma, noise reduction
  over VISCA-over-IP / HTTP, with a configurable camera address
- **Local settings** — source, camera address, save folder, prefix, sequence, reference
  points and overlay presets persist in a local JSON file

---

## Requirements

- macOS 14+ (Apple Silicon or Intel) or Windows 10/11 x64, **Python 3.11** (from `.python-version`)
- For NDI: the **NDI runtime** installed (e.g. NDI Tools) or `libndi.dylib` alongside the app
- For the jog wheel: an **Elgato Stream Deck** (Stream Deck **Plus** has the rotary dials) and
  `hidapi` (installed via `requirements.txt`; on macOS also `brew install hidapi` if needed)

---

## Run from source (fastest way to test)

```bash
cd vto-desktop
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-build.txt -c constraints.txt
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
brew install create-dmg      # optional, nicer DMG
./build_dmg.sh               # builds, self-tests the app, -> vto-desktop/VTO.dmg
```
The build is **unsigned** (fine for personal use). First launch: right-click **VTO.app → Open**,
or `xattr -dr com.apple.quarantine "/Applications/VTO.app"`. Code signing / notarization is
only needed for wider distribution.

### In the cloud (no Mac or PC needed to build)
Push this repo to GitHub. There are **three separate workflows** under `.github/workflows/`
(in the **repo root**), one per platform. Each one, with **one and the same Python 3.11**:
installs the pinned dependencies (`requirements-build.txt` + `constraints.txt`) → `pip check` →
runs the **full unit test suite** → builds with PyInstaller → runs `VTO --self-test` on the
**packaged** app (fails if any dependency is missing from the bundle) → uploads its installer. Each starts automatically on push and can also be started manually
via **Run workflow**, and each succeeds or fails independently of the others.

| Workflow (Actions tab) | Runner | Artifact | File |
|------------------------|--------|----------|------|
| **VTO — macOS (Intel)** | `macos-15-intel` | `VTO-macOS-Intel` | `VTO-Intel.dmg` |
| **VTO — macOS (Apple Silicon)** | `macos-15` | `VTO-macOS-AppleSilicon` | `VTO-AppleSilicon.dmg` |
| **VTO — Windows** | `windows-latest` | `VTO-Windows-Setup` | `VTO-Setup.exe` (installer) |

Open the run of the workflow for your platform, and download the artifact from **Artifacts**:

- **Intel Mac** → `VTO-macOS-Intel` → open `VTO-Intel.dmg`, drag VTO to Applications.
- **Apple Silicon Mac** (M1/M2/M3/M4) → `VTO-macOS-AppleSilicon` → open `.dmg`, drag to Applications.
- **Windows PC** → `VTO-Windows-Setup` → double-click `VTO-Setup.exe`, follow the wizard.

Both Mac versions run **natively** (no Rosetta). They are built on separate Intel / Apple
Silicon runners rather than as one universal binary, which is more reliable with these video
libraries.

> If a Mac app shows "not supported", you downloaded the wrong architecture — grab the other one.
> (The unsigned-app warning is different; see "First launch" above.)

#### macOS signing / notarization (optional)
The Mac workflows ship an **unsigned** app by default. If you add these GitHub Actions secrets,
both Mac builds will automatically sign, notarize and staple the `.dmg` (via
`sign_and_notarize.sh`) so macOS opens it without the right-click step:
`MACOS_CERT_P12`, `MACOS_CERT_PASSWORD`, `MACOS_SIGN_IDENTITY`, `AC_APPLE_ID`, `AC_PASSWORD`,
`AC_TEAM_ID`.

#### Windows installer
`VTO-Setup.exe` is built with **Inno Setup** (`installer/vto.iss`) and installs VTO into
Program Files with a Start-menu shortcut. The Windows app is **not signed yet**, so on first
launch SmartScreen shows an "unknown publisher" prompt — click **More info → Run anyway**.

---

## Releases, version and updates

**Make a release** (all three installers are built, tested and published together):
- push a tag: `git tag v1.2.3 && git push origin v1.2.3`, **or**
- GitHub → **Actions → VTO — Release → Run workflow** → enter `1.2.3` (VTO creates tag `v1.2.3`).

The release workflow (`.github/workflows/release.yml`) validates the version (form `1.2.3`, not
already used), runs the three build workflows with that version, and publishes a GitHub Release
with `VTO-1.2.3-macOS-Intel.dmg`, `VTO-1.2.3-macOS-AppleSilicon.dmg`,
`VTO-1.2.3-Windows-Setup.exe`, `SHA256SUMS.txt` and a **"Wat is er nieuw"** text
(`tools/release_notes.py`): the `## 1.2.3` section of `CHANGES.md`, else its `## Unreleased`
section (only if it changed since the previous release), else the commit titles since the
previous tag. The same text appears in VTO's update notice. Normal pushes still
build development versions (`0.1.0-dev.<run>`) as workflow artifacts, without a release.

**Version in the app:** the title bar shows e.g. `VTO — Video Take-Off · v1.2.3 · build
2026-12-02 10:15 UTC` (from `vto/_build_info.py`, written by CI via `tools/write_build_info.py`;
running from source shows *ontwikkelversie*). **Help → Over VTO** also shows commit and repository.
The version is also set in the Mac app (`CFBundleShortVersionString`) and the Windows installer.

**Public download repository (source stays private):** the release workflow also publishes the
installers to `<owner>/VTO-releases` (or the repository in the Actions variable
`VTO_RELEASES_REPO`), and builds check *that* repository for updates (`UPDATE_REPO` in the build
info). One-time setup:
1. Create a **public** repository `VTO-releases` with a README (it needs one commit).
2. Create a fine-grained personal access token: *Settings → Developer settings → Fine-grained
   tokens*, repository access **only VTO-releases**, permission **Contents: Read and write**.
3. In **VTO2 → Settings → Secrets and variables → Actions**, add secret **`RELEASES_TOKEN`**.
Without the secret the release still succeeds, with a warning that the public copy was skipped.
Versions up to 0.2.0 checked the private repository and never see updates: install the next
release once by hand, and from then on the notice works.

**Update notice:** shortly after start VTO asks GitHub for the latest release. If it is newer, a
window offers **Downloaden** (opens the installer for this Mac/PC), **Later** or **Deze versie
overslaan**. **Help → Controleren op updates…** checks on demand.
> **Private repository:** GitHub only shares release information of a private repository with a
> login token, which can't be shipped safely inside the app. VTO then stays silent at start-up and
> the manual check says *"de repository is privé of heeft nog geen release"*. The notice works as
> soon as the repository is made public (Settings → General → Danger Zone → Change visibility).

## Dependencies

| File | Purpose |
|------|---------|
| `.python-version` | Python version for CI and builds (**3.11**) |
| `requirements.txt` | Runtime packages with allowed version ranges |
| `requirements-build.txt` | `requirements.txt` + PyInstaller (tests and packaging) |
| `constraints.txt` | Exact versions used by CI / builds, verified for macOS Intel, macOS Apple Silicon and Windows |

Always install with `python -m pip install -r requirements-build.txt -c constraints.txt`.
Verified combination: Python 3.11 · numpy 2.4.6 · opencv-python 4.14.0.94 · PySide6 6.9.3
· requests 2.34.2 · openpyxl 3.1.5 · psutil 7.2.2 · cyndilib 0.1.4 · PyInstaller 6.22.3.
The Mac builds need **macOS 14+** (the opencv-python Intel wheel and the numpy wheels chosen on
the macOS 15 runners target macOS 14). numpy 2.5 needs Python 3.12.

**Adding a dependency:** add it to `requirements.txt` (range) **and** `constraints.txt` (exact pin).
`tests/test_dependencies.py` scans every `import` in the app and fails CI if a third-party module
is not declared, not installed, or pinned outside its range. The PyInstaller spec bundles all
`vto` modules automatically, and the packaged-app self-test catches anything left out.
Dependabot (`.github/dependabot.yml`) proposes weekly version updates as pull requests, which run
the same three workflows.

## Tests

```bash
cd vto-desktop
./run_tests.sh        # installs the pinned dependencies, pip check, full test suite
```
These cover geometry, reference/calibration, naming, config, overlay, auto-detection, results,
Excel export, Atletiek.nu parsing, network helpers and the dependency guard. UI, video I/O and
hardware are verified by you on the Mac / PC.

---

## Project layout

```
vto-desktop/
├── main.py                     # entry point
├── requirements.txt
├── vto.spec                    # PyInstaller spec (.app / .exe)
├── build_dmg.sh                # macOS .app + .dmg build
├── sign_and_notarize.sh        # optional macOS signing/notarization (CI)
├── installer/vto.iss           # Inno Setup script -> VTO-Setup.exe (Windows)
├── run_tests.sh
├── (repo root) .github/workflows/  # build-macos-intel.yml, build-macos-apple-silicon.yml, build-windows.yml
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
- **NDI**: on launch VTO scans the local network for NDI sources and lists them in the
  SOURCE picker (press **Vernieuwen** to rescan). This scan triggers the macOS
  **Local Network** permission prompt on first run — choose **Allow**. You can later toggle it
  under **System Settings → Privacy & Security → Local Network → VTO**; if it is off, VTO shows
  a hint pointing there. RTSP and the ZowieCam address can always be entered manually.
  Distributing the NDI runtime is subject to NewTek/NDI licensing.

## Roadmap
- **Phase 2 — Windows signing**: code-sign `VTO-Setup.exe` to remove the SmartScreen warning.
- **Phase 3**: sessions/athletes, clip browsing, export/sharing, multi-camera.
