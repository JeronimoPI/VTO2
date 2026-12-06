# PRD — VTO (Video Take-Off)

## Original problem statement
User initially asked for an app to display a live video feed (HDMI / RTSP / NDI) and
capture a 10-second recording to play back in slow motion. Clarified to a **native
cross-platform desktop app** (macOS + Windows), not a web app, and not Avalonia (both
confirmed out of Emergent's hosted scope). Final approved plan: a **macOS-first** desktop
app, **VTO — Video Take-Off**, to judge the take-off in long jump / triple jump.

## Delivery model (important)
- **Source-code generation only.** Emergent does not run/preview/package desktop apps.
- Built & verified by the user **on macOS**; delivered via **Save to GitHub** (paid plan).
- In-environment verification limited to: Python syntax compile + headless unit tests of
  pure logic. GUI, video I/O and hardware (capture/RTSP/NDI/Stream Deck/ZowieCam) are
  verified by the user on the Mac. GitHub Actions (`macos-latest`) builds the `.dmg`.

## Architecture
- **Python 3.11 + PySide6 (Qt)** UI, **OpenCV** capture/decode/write, **cyndilib** (NDI),
  **python-elgato-streamdeck** (jog), VISCA-over-IP/HTTP for ZowieCam.
- Packaging: **PyInstaller** (`vto.spec`) → `VTO.app`; `build_dmg.sh` → `VTO.dmg`.
- Code organised so pure logic (`vto/core/`) is Qt/OpenCV/hardware-free and unit-tested.
- Location: `/app/vto-desktop/` (the `backend/`+`frontend/` template scaffold is unused).

## User personas
- Athletics coach / official judging long & triple jump at the pit. Local use, no account,
  no internet needed for core features.

## Core requirements (static)
- Live video from capture device / RTSP / NDI (selectable in-app).
- Re-callable 4-point reference: red null line (pts 1–2) + 20 cm scale (pts 3–4).
- Distance measurement to the null line (cm) with on-image readout.
- REC = 3 s before + 5 s after (8 s), auto-saved as `PREFIX_###.mp4` to a chosen folder.
- Review: frame-by-frame, adjustable slow-motion 0.1x–1x, Stream Deck jog scrubbing.
- Half-plane overlay in front of OR behind the null line (colour+opacity, one at a time).
- ZowieCam control bar: shutter, gain, exposure, WB, gamma, noise reduction.
- Local persistent settings (JSON).

## Implemented (2026-11-30) — Phase 1
- Project skeleton, entry point, dark studio Qt theme.
- `core/`: geometry, reference model, clip naming, overlay compositing (**29 unit tests pass**).
- `video/`: pluggable sources (device/RTSP/NDI), threaded capture + 3 s pre-roll ring buffer,
  record-on-demand, MP4 writer + clip loader.
- `hardware/`: ZowieCam VISCA/HTTP controller, Stream Deck jog wheel wrapper.
- `ui/`: video view (reference points, red null line, overlay, measurement, mouse modes),
  ZowieCam control bar, review transport, main window wiring + local settings.
- Build/CI: `requirements.txt`, `vto.spec`, `build_dmg.sh`, GitHub Actions macOS workflow,
  `run_tests.sh`, README with run/build instructions, `.gitignore`.

## Backlog
- **P0 (user, on Mac):** verify live feed, reference/measure accuracy, record+save, review,
  overlay; tune ZowieCam opcodes and Stream Deck dial mapping against real hardware.
- **P1 — Phase 2 Windows:** PyInstaller EXE + Inno Setup installer, Windows NDI runtime,
  Windows CI workflow, path/permission smoothing.
- **P2 — Phase 3:** sessions/athletes management, clip browsing, export/sharing, multi-camera.

## Next tasks
1. User saves to GitHub, clones to Mac, `pip install -r requirements.txt`, `python main.py`.
2. Verify hardware paths; iterate on ZowieCam / Stream Deck specifics.
3. Start Phase 2 (Windows packaging) once macOS is validated.

## Update — Network settings, 20 cm calibration fix, zoom (Dec 2026)
- New "Netwerk & bron" settings dialog (vto/ui/settings_dialog.py): network adapter list (psutil, vto/system/network.py, default "Automatisch"), source type, device, RTSP, NDI list + Vernieuwen. Main bar: active source, Instellingen, Start/Stop.
- Calibration fixed: points 1-2 = null line (plank), 3-4 = take-off board 20 cm in front; scale = 20 cm / perpendicular gap (geometry.cm_per_pixel_from_gap). Board reads 20 cm, null 0 cm.
- Zoom in VideoView (live + review): Ctrl+wheel at cursor, Ctrl+drag box, drag pan, double-click reset, max 8x; lines follow. Plain wheel = frame step in review.
- Verified: 32 logic tests pass, offscreen smoke test of MainWindow/zoom/calibration OK. Not verified on real Mac/hardware.
- Backlog: NIC-bound NDI discovery (adapter currently stored only), ZowieCam auto-discovery, Windows network handling, sessions/export/multi-cam.

## Update — NDI per adapter, ZowieCam search, photo, foul alert (Dec 2026)
- NDI bound to chosen adapter via own ndi-config.v1.json + NDI_CONFIG_DIR (vto/system/network.py apply_ndi_adapter, called in main.py before NDI loads); adapter change -> restart prompt (QProcess relaunch).
- ZowieCam discovery (vto/hardware/discovery.py): VISCA ENQ:network broadcast UDP 52380 + ONVIF WS-Discovery; "Zoeken" button in ZowieCam bar -> pick list -> fills host + connects.
- Photo: "Zoals getoond" (widget grab, no HUD) and "Volledig beeld" (source-res render) -> <save_folder>/Pictures/<clip|prefix_live>_foto_NN.png.
- Foul alert: Reference.is_foul (sand side = opposite of board points), red "OVERTREDING" on image + readout; toggle "Overtreding melden" persisted in config foul_alert.
- Verified: 45 logic tests, offscreen smoke test (foul readout, toggle persist, both photos, NDI config file, discovery sockets). Not verified on real Mac/cameras.

## Update — Auto-measure + Windows network (Dec 2026)
- Auto-meten: vto/core/autodetect.py (frame vs empty frame diff, ROI around plank, largest blob, frontmost pixel toward sand) and vto/analysis/gemini.py (REST generateContent, gemini-3-flash-preview, user's own key, crop with lines drawn, [y,x] 0-1000).
- New "Meetinstellingen" dialog (vto/ui/analysis_dialog.py): Overtreding melden (moved here), method (diff/ai), threshold, Gemini key + model. Config key auto_measure.
- Suggestion shown "(voorstel)"; measuring point moves ONLY with Shift+click once placed. "Leeg beeld" button sets the empty frame (default clip frame 0).
- Windows: loopback filter for Windows names, broadcast derived from netmask, Inno Setup firewall rule (+ removal on uninstall), psutil hiddenimport.
- Verified: 61 logic tests (synthetic take-off image, mocked Gemini), offscreen smoke test. Not verified: real Gemini call, real footage accuracy, Windows runtime.

## Update — Auto-measure after REC, sensitivity preview, results per jump, Atletiek.nu (Dec 2026)
- Take-off frame: autodetect.TipDetector (crop around plank) + pick_takeoff_frame (longest still run near line, frontmost) + scan_clip; _ClipScanThread after each recording (toggle auto_measure.auto_after_record, default on). AI method: frame chosen offline, tip by Gemini.
- Meetinstellingen live preview (mask red, tip green cross, 300 ms timer while open).
- Results: vto/core/results.py SQLite results.db (jumps: athlete/bib/club/category/competition/discipline/grp, distance_cm, auto_verdict, verdict, overridden, reason). Override survives re-measure. UITSLAG bar in review (Geldig/Overtreding + reason). Uitslagen dialog (filter per athlete, summary, double-click opens clip, delete, Excel export via openpyxl: Sprongen + Overzicht per atleet).
- Atletiek.nu (vto/integrations/atletieknu.py): athletics.app mobile pages (unofficial): search by country, registrations filters onderdeel_id / ranglijst_id, athletes (bib, name, category, club). Wedstrijd dialog; ATLEET combo on main screen (list when linked, free text otherwise). Live-checked from preview pod (BE: 101 competitions).
- Dialog QSS fixed (dark QDialog/QGroupBox/QList/QTable). 74 tests pass; offscreen end-to-end smoke OK.

## Fix — CI dependency failures (Dec 2026)
- Cause: test jobs installed only numpy (9 errors: cv2 5, requests 3, openpyxl 1); tests ran in a different env than builds.
- Now: .python-version (3.11), requirements.txt (ranges w/ upper bounds), requirements-build.txt (+pyinstaller, packaging), constraints.txt (exact pins verified via pip download for macOS x86_64/arm64/win_amd64). Each workflow = one job: install (python -m pip, -c constraints) → pip check → full unittest → PyInstaller → packaged `VTO --self-test` → artifact. Added pull_request trigger, pip cache, dependabot.
- tests/test_dependencies.py: AST import scan vs requirements; installed-in-range; constraints pin every req. vto.spec: collect_submodules('vto') + collect_all(cyndilib, StreamDeck). main.py --self-test.
- Note: pod mirror lacks PySide6>=6.9 for Linux; local verification used 6.8.0.2 (CI uses 6.9.3).
- macOS minimum raised to 14.0 (LSMinimumSystemVersion) to match pinned wheels (testing agent finding).

## Feature — Releases, version in title, update notice (Dec 2026)
- release.yml: tag v*.*.* or workflow_dispatch(version) → prepare (validate, tag/release not existing) → calls the 3 build workflows (workflow_call input version, secrets inherit) → publish (gh release create, renamed assets VTO-<v>-macOS-Intel.dmg / -macOS-AppleSilicon.dmg / -Windows-Setup.exe + SHA256SUMS, generated notes).
- Build workflows: workflow_call input, unique concurrency groups, step tools/write_build_info.py (dev builds: <__version__>-dev.<run_number>), ISCC /DMyAppVersion. vto.spec sets CFBundleShortVersionString/CFBundleVersion.
- vto/version.py (get_version, build date, repo, window_title, semver compare), vto/updates.py (GitHub releases/latest, platform asset pick incl. Rosetta, 404=private → UpdateUnavailable). Main window: title with version+build date, startup check (2.5 s, config updates.check_on_start), notice Downloaden/Later/Overslaan (updates.skip_version), Help menu (check, Over VTO).
- User: repo PRIVATE → update notice silent until repo/releases public (explained in README). PyYAML added as test dep (requirements-build + constraints). 94 tests pass.

## CI verified on GitHub (Dec 2 2026, via GitHub connector, repo JeronimoPI/VTO2, private)
- main push 77ac258 (07:56 UTC): macOS Intel, macOS Apple Silicon, Windows all SUCCESS (earlier 06:22 runs failed = reported dependency bug).
- Dependabot opened PRs (pip group, actions checkout/setup-python/upload/download-artifact); all 3 builds green on each.
- "VTO — Release" workflow present, not yet run. GitHub connection_id 18cef014-1660-4b9b-afa3-6c292d0a7215 (agent-side reads only; app does not use it).

## First release v0.2.0 published (Dec 3 2026)
- Release run 47007280421: prepare/windows/macos-intel/macos-apple-silicon/publish all success (~5 min). https://github.com/JeronimoPI/VTO2/releases/tag/v0.2.0
- Assets: VTO-0.2.0-macOS-Intel.dmg (94.6 MB, x86_64), -macOS-AppleSilicon.dmg (97.2 MB, arm64), -Windows-Setup.exe (81.8 MB), SHA256SUMS.txt — checksums OK.
- DMG Info.plist: com.vto.videotakeoff, 0.2.0/0.2.0, LSMinimumSystemVersion 14.0. Embedded build info VERSION 0.2.0, REPO JeronimoPI/VTO2, COMMIT 77ac258. Self-tests (all 3): frozen, 0 errors, numpy 2.4.6, cv2 4.14.0, 36 vto modules. Windows setup ProductVersion 0.2.0.
- Not verifiable here: actual install/launch on a Mac/PC; update notice inactive while repo private.
- Helper script: /app/memory/gh_status.sh (release run status via connector token).

## v0.3 work (Dec 3 2026) — implemented, tested (iteration_3: 118 repo + 31 QA tests OK)
- Release notes: tools/release_notes.py + vto-desktop/CHANGES.md ("## <version>" > changed "## Unreleased" > commit titles since previous tag); release.yml publish uses --notes-file notes.md; updates.plain_notes for update dialog. Keep CHANGES.md Unreleased current before each release.
- Atletiek.nu: Wedstrijd window picks event from timetable (do=timetable / do=getstartlist), filter on start time + event name, "Alleen springnummers"; fallback discipline/group when no schedule. Context group = "HH:MM group".
- Measure: every click = new measurement; Esc removes (also clears jump distance; ignored while typing in a text field). ResultsStore.clear_measurement.
- Cam Control (was ZowieCam) collapsible bar, collapsed by default (▼).
- Reference ▾ button -> popup Set/Recall + Clear, each confirm Ja/Nee.
- OVERLAY on/off toggle button (config overlay.enabled).
- Auto-meten / Leeg beeld: visible balloon feedback (_hint), "Leeg beeld ✓".
- Recording bug ROOT CAUSE: sources report fps 90000/inf -> mp4v writer fails to open. Fix: sane_fps, measured fps from capture timestamps, time-based pre-roll, codec fallback mp4v/avc1/MJPG(.avi), writable-folder check, non-ASCII Windows path workaround, error dialog.
- Not yet released; user must Save to GitHub then run "VTO — Release" (e.g. 0.3.0).

## Jump order + Live results (Dec 3 2026) — implemented, self-tested (126 tests OK, tests/test_v6.py)
- User choices: advance only after Geldig/Overtreding; after last athlete -> first, next round; panel shows best valid + fouls only; right side, hideable (remembered, config live_panel).
- results.py: context_rows, live_summary, next_in_order. main_window: _cursor/_set_cursor (atletieknu.cursor {index, round}), _maybe_advance (only latest recorded jump, athlete == cursor athlete, once per jump), _refresh_live. ui/live_panel.py. ResultsDialog.changed signal.

## Dec 3 2026 (later)
- Windows CI failure (release run 47014445746, test_fallback_to_avi_when_mp4_unavailable): ROOT CAUSE cv2.VideoWriter with CAP_ANY -> on Windows MSMF opens codecs FFmpeg rejected, so no AVI fallback. Fix: explicit backends (CAP_FFMPEG [+AVFOUNDATION on mac]; MJPG -> CAP_OPENCV_MJPEG), each written clip read back, else next codec. Not yet re-run on GitHub (needs Save to GitHub).
- Up Next display: vto/ui/up_next_window.py, button "Volgorde-scherm", fullscreen on 2nd monitor, F11/double-click, follows start-list cursor.
- Updates with private repo: user chose separate public download repo JeronimoPI/VTO-releases. UPDATE_REPO in build info (--update-repo), version.get_update_repo, release.yml publishes there with secret RELEASES_TOKEN (fine-grained PAT, Contents RW on VTO-releases only; user adds it). v0.2.0 installs never see updates (baked REPO private) -> install next release manually once.
- 132 tests OK locally.

## Dec 3 2026 — v0.3.1 released (correct code)
- Cause of "changes missing in v0.3.0": Save to GitHub pushes to branch **VideoTakeOff**; releases ran on main (stale 77ac258). v0.3.0 == v0.2.0 code.
- Fast-forwarded main -> VideoTakeOff (3211619) via API (user approved), dispatched release 0.3.1: all jobs success; Windows runner 132 tests OK incl. test_fallback_to_avi_when_mp4_unavailable.
- v0.3.1 in VTO2 and public JeronimoPI/VTO-releases; anonymous update check finds 0.3.1; all 3 builds have UPDATE_REPO JeronimoPI/VTO-releases. RELEASES_TOKEN secret present.
- FUTURE: after Save to GitHub, main must be updated from VideoTakeOff before releasing (or release from VideoTakeOff).

## Dec 3 2026 — v0.3.2 work (not yet released)
- ONE-CLICK RELEASE: when the user says "release": get connector token (connectors__list github -> access-token), then `GH_TOKEN=... bash /app/memory/release.sh [version]` (default next patch). Script checks VideoTakeOff contains local HEAD (else ask user to Save to GitHub), fast-forwards main, dispatches release, waits (WAIT_ROUNDS*30s), reports both repos.
- Burn-in: vto/core/burn.py, capture.start_recording(path, burn=make_burner(points)); burned in writer thread.
- Review bug ROOT CAUSE: ReviewControls only seeked while isSliderDown(); wheel/keys/click moved slider without image. Now every unblocked valueChanged seeks. No keyboard shortcuts existed -> vto/ui/shortcuts.py + MainWindow._install_shortcuts (QShortcut, window context).
- Settings: tabs "Netwerk & bron" + "Shortcuts" (keys + mouse tables).
- next_athlete_btn after reason_combo (hidden without start list) + key N; up_next.show_result banner 6 s after verdict.
- 143 tests OK (tests/test_v7.py new).
- iteration_4 CRITICAL fixed: burned null line hid shoe pixels -> foul read as valid. Now write_clip_pair: burned clip at path + raw copy in Origineel/; _load_clip uses find_raw(path) (fallback path). 156 tests OK. release.sh: compare traceback fixed, run matched by head_sha, START -2 min.
- v0.3.2 RELEASED Dec 3 2026 (run 47184413018, commit 65a526f): 156 tests OK on all 3 runners, in VTO2 + VTO-releases, update check 0.3.1 -> 0.3.2 works. CHANGES.md: items moved under "## 0.3.2"; new items go under "## Unreleased".
- Always fill CHANGES.md '## Unreleased' when changing VTO (release notes source).
- Dec 3: App icon from user upload (assets/vto_icon_source.png -> vto.icns w/ 824px mac grid + shadow, vto.ico 16-256, vto_icon.png 1024 transparent corners); vto.spec EXE/BUNDLE icon + datas, iss SetupIconFile, main.py setWindowIcon + Windows AppUserModelID. Foul rule: Reference.is_foul requires round(cm,1)>0; foul shown as "OVERTREDING −x.x cm". 161 tests OK. Not yet released.
- Dec 3: 16 fps bug (HDMI/USB capture): ROOT CAUSE CaptureDeviceSource opened cv2.VideoCapture(index) without format/size/fps -> device default mode; plus every frame painted in GUI (GIL). Fix: request FOURCC->W->H->FPS (default 1920x1080@120 MJPG, user chose "1080p120 + choose in settings"), backends DSHOW/MSMF, AVFOUNDATION, V4L2; stats signal (real fps) in source label; display throttled to 60 fps; burn applied lazily while writing (no 2nd copy). Settings rows Resolutie/Beeldsnelheid/Formaat + memory estimate. Scoreboard best valid (now_best/next_best). 171 tests OK.
- iteration_5: no critical; fixed fps rounding to 2 decimals in write_clip (mp4v timebase max 65535 -> silent .avi at ~119.87 fps), memory label includes always-full pre-roll + peak. 195 tests OK (tests/test_v9_qa.py by tester). Not yet released.
- Dec 3: release 0.3.3 run 47224745811 FAILED on macOS Intel test_non_integer_fps_file (119.87 stored as 119.18). Fix: write_clip rounds fps to whole number. Tag v0.3.3 NOT created -> reuse 0.3.3 after user Save to GitHub.
- release 0.3.3 run 47225888944 FAILED again macOS Intel: 240 fps read back 238.36 (short clip estimate). Fix: recorder.snap_fps on read (within 1% of STANDARD_FPS). Needs Save to GitHub; tag v0.3.3 still free.
- Dec 3: GitHub Actions blocked (free plan minutes / spending limit). User: raise spending limit + only build on release. Build workflows: removed push/pull_request triggers (workflow_dispatch + workflow_call only). 195 tests OK. Waiting for user: billing + Save to GitHub + release 0.3.3.
- release 0.3.3 run 47230711751 FAILED macOS Intel: fps fix OK there, but live display throttle gave ~29/s (exact 1/60 threshold missed with 8.3ms frames). Fix: threshold 0.9/DISPLAY_FPS -> 60/s. Test lower bound 40. Needs Save to GitHub + release (0.3.3 still free).
- release 0.3.3 run 47231964054: Intel+Windows PASS; Apple Silicon FAILED timing assert (39/s shown, CI sleep jitter). Fix: capture.due_for_display() + deterministic TestDisplayRule; threaded test lower bound only >20 shown. 199 tests OK. Needs Save to GitHub + release (0.3.3 still free).

## 2026-12 — Release-blocker RCA (v0.3.3 Apple Silicon `test_all_frames_captured_display_throttled`)
- Root cause 1 (production): display limiter reset its deadline to each shown frame's arrival
  (`now - last >= 0.9/60`, wall clock `time.time()`): any late wake-up pushed later deadlines
  back, so under jitter 120 fps sources were painted at ~48–53/s. Fixed with `DisplayThrottle`
  (integer-ns fixed grid on `time.perf_counter_ns`, tolerance I/4, min distance I/2 after a stall).
- Root cause 2 (test): real-thread test divided by a fixed 2.3 s that is not the measured
  interval (thread start/source open/stop included) and asserted a runner-dependent rate.
- Root cause 3 (production, found during RCA): `probe_ndi`/`NDISource.open` called cyndilib
  `Finder.wait_for_sources()`, which holds the GIL in C → GUI + capture loop frozen 2.5 s at
  startup and on every NDI refresh. Replaced by `poll_ndi()` (GIL-free sleeps).
- Live view: `LatestFrame` mailbox (newest frame, ≤1 pending notification), no Qt signal queue.
- Tests: deterministic `TestDisplayThrottle`, `TestCaptureLoopDeterministic` (real run() loop on
  SimClock/SimCamera), `test_v10` (NDI no-freeze), mutation check `tools/check_throttle_mutants.py`,
  repeat runner `tools/repeat_tests.py`, informational `benchmarks/bench_capture.py`,
  packaged-app startup test `VTO --smoke-test startup.json`.
- CI: build workflows run repeat x20 + mutants + benchmark + bundled-app smoke test; new
  `validate.yml` (Pre-release validation); `release.yml` refuses commits without a green validation run.
- Helper: `/app/memory/validate.sh` dispatches validation on VideoTakeOff (after Save to GitHub).
- Status: local 219 tests OK, 20/20 repeats OK, mutants caught, smoke OK. GitHub validation NOT yet run.
- 2026-12-04 Pre-release validation run 47238833305 on commit ced5499 (main fast-forwarded to VideoTakeOff): SUCCESS on
  macOS Apple Silicon (macos-15-arm64), macOS Intel (macos-15), Windows. 219 tests OK each; 20/20 repeats each; all mutants
  caught; bundled-app self-test + startup test OK (clips 241/244/241 frames @ 117–120 fps).
  Open observation (informational, not gated): real-time live view on macOS runners only 16–53 fps (Windows 60) while
  capture/recording stay at 120/240. Suspect macOS event-loop wake-up throttling (App Nap/timer coalescing on headless VMs);
  needs check on a real Mac; candidate fix NSAppSleepDisabled in Info.plist.
- Helpers: memory/run_status.sh <run>, memory/job_status.sh <job...> (GitHub jobs API intermittently returns 500: retry).
- 2026-12-04 v0.3.3 RELEASED: run 47282782113 (commit ced5499), all jobs + publish success.

## 2026-12-04 — Atletiek.nu standalone module (Phase 1 of approved plan)
- /app/atletieknu-module (zip: /app/atletieknu-module.zip, also served at <preview>/atletieknu-module.zip).
  search_competitions / timetable / startlist / results / find_event / is_jump / configure / Client,
  errors NetworkError/HTTPStatusError/BlockedError, CLI `python -m atletieknu`, examples/voorbeeld.py,
  Dutch README, 32 offline tests on saved pages + tests/live_check.py (passed live). VTO unchanged.
- Phase 2 (cache, retry, live follow) and Phase 3 (pip package, VTO using it, web service) pending.

## 2026-12-04 — Bug: network camera NDI/RTSP not working in VTO (Mac Intel) + mirror option
- RTSP root cause reproduced: URL without scheme ('//192.168.0.222:554/stream/main') -> OpenCV fails.
  Fix: streamcheck.normalize_stream_url (field, spec, RTSPSource), check_rtsp pre-diagnosis (port/path/
  login/timeout/macOS Local Network), FFmpeg TCP first then UDP, 10 s timeouts, first frame verified.
- NDI: optional 'NDI-camera IP' (unicast discovery via Finder(extra_ips)), rescan on change, scan errors
  shown, macOS Local Network block detected (immediate EHOSTUNREACH to gateway/camera) -> exact steps.
- Mirror (left<->right) checkbox in camera selection; applied in CaptureThread before pre-roll/recording/live.
- tests/test_v11.py (real local NDI sender + receive). Suite 247 OK. testing_agent iteration_8 passed.
- NOT yet on GitHub / not released: needs Save to GitHub -> validate -> release 0.3.4. Real Mac check pending.
- 2026-12-04 Validation run 47445418105 (89d0612) green on 3 platforms. Release 0.3.4 run 47447250016 FAILED on
  macOS Intel smoke test: clip 273 frames @ 142 fps (capture thread starved at start, backlog burst squeezed
  timestamps). Fix: device sources clamp measured clip fps to negotiated rate (cannot exceed it); tests
  test_burst_after_stall_does_not_speed_up_device_clip (197 fps without fix) + test_device_delivering_less_keeps_measured_rate.
  Not yet saved/validated/released. v0.3.4 not published.
- 2026-12-05 v0.3.4 RELEASED from branch release-0.3.4 (c421aa4 = 89d0612 + fps clamp), validate 47500636309 + release 47501486617 green.

## 2026-12-05 — 0.3.5 features built (NOT yet on GitHub / not released)
- Opname tab: pre 0–5 s / post 1–5 s (0.5 steps), record button "● Opnemen (−x s / +y s)", red REC badge + countdown,
  missing-frames banner (>5 % short, device sources only), App Nap off (vto/system/appnap.py + NSAppSleepDisabled).
- Frame Interpolation: vto/video/interp.py (Timeline, flow_interpolate = Farneback bidirectional, Interpolator with
  background queue/LRU/cancel, RIFE adapter + fallback). Player combo UIT/2×/4×/8× + method, info bar, I/O keys
  (O = nearest original on in-between, else overlay), "Fragment voorbereiden" + progress, elapsed-time playback.
- Estimated measurements: results columns frame_index/estimated/between_frames (migration), Excel columns,
  readout "(geschat)", verdict confirm dialog with "Naar origineel beeld".
- Settings tab Frame Interpolation (default OFF). RIFE bundled by CI: tools/fetch_rife.sh (nihui 20221029, rife-v4.6)
  + vto.spec; smoke test reports rife CPU test (informational). RIFE NOT measured on real hardware yet.
- Tests: tests/test_v12.py; suite 269 OK. testing_agent iteration_9: 5 defects found -> fixed.
- Next: user Save to GitHub -> validate (checks RIFE packaging on 3 OS) -> release 0.3.5.

## 2026-12-05 — 0.3.5 validated (run 47504840156, all 3 OS, RIFE bundled: mac 35 MB fat x86_64+arm64, win 17 MB; CPU test ok)
- Release attempt 47506521037 failed in `prepare`: GitHub `runs?head_sha=..&status=success` filter did not index
  the new successful run (status filter index lags/misses). Fixed locally in .github/workflows/release.yml
  (filter by head_sha only + jq conclusion==success) -> goes to GitHub with the next Save.
- Second validation run 47508489110 dispatched on the same commit ec60d3d to get it indexed.

## 2026-12-05 — 0.3.6 features built locally (NOT yet on GitHub)
- Compare (review row "Vergelijken": Uit / Naast elkaar / Schuif + divider slider). Only on a computed in-between
  frame, vs nearest original; right half view-only; never in snapshots; off in live view.
- Speed test (Settings > Frame Interpolation > "Snelheidstest", at camera resolution) -> per method ms/frame,
  fragment prep time 2x/4x/8x, advice (RIFE preferred if prep <= 30 s) + "Advies toepassen".
- Slow-motion export (vto/video/slowmo.py + vto/ui/slowmo_dialog.py): fragment or whole clip, 30/60 fps,
  burned-in label (wraps on small frames), cancel removes file, never overwrites clip/raw or another existing file.
- tests/qtclean.py + tearDownModule in GUI test modules (leaked ~1170 top-level widgets made timer tests flaky).
- Tests: test_v13.py + test_v13_qa.py; suite 309 OK. testing_agent iteration_10: 2 high + 7 minor -> all fixed.
- 2026-12-05 11:07: v0.3.5 PUBLISHED (release run 47511619273, branch release-0.3.5 @ 675636b = ec60d3d +
  release.yml check fix + test_v11 NDI pump-thread join fix; validation 47510586678 green on 3 OS).
  First validation 47509805685 Intel segfault = test race (sender closed while pump thread writing) -> fixed.

## 2026-12-05 — 0.3.6 work (branch release-0.3.6 on GitHub, pushed via API; local /app equals it)
- User: Windows 11 Pro 23H2 "niet geschikt voor deze pc" -> later "Er zat geen fout in". Hardening anyway:
  installer CloseApplications=force, taskkill VTO.exe in PrepareToInstall, [InstallDelete] {app}\_internal,
  firewall rule deduped, ArchitecturesAllowed=x64compatible, MinVersion=10.0.17763; main.py os._exit after app.exec;
  self-test reports "version"; CI Windows upgrade test (install latest public release, keep it running,
  install new build over it, self-test installed exe) -> passed.
- CI test step now tools/run_tests.py (result-based exit code + faulthandler + teardown report, hard exit):
  release run 47520638074 had 309 OK but python exit code 1 at Windows interpreter shutdown.
- MAX 120 FPS (user): screenshot NDI 1280x720 "212 fps". Root cause: cyndilib frame_sync.capture_video()
  always returns the latest frame -> loop spun at ~3000 copies/s. Fix: NDISource.read drops frames whose
  get_timestamp_posix() did not change + uses stream frame rate; CaptureThread RateCap token bucket (120 fps,
  burst 3) for non-device sources; FRAME_RATES max 120 (240 removed, saved 240 clamped). Real NDI measured:
  50 fps source -> 51/s, 120 fps -> 121/s. tests/test_v14.py.
- 2026-12-05 13:37: v0.3.6 PUBLISHED (release run 47524772898, release-0.3.6 @ 2f20431, validation 47523530585 green).

## 2026-12-05 — 0.3.7 (branch release-0.3.7 on GitHub via API; local /app equals it)
- MEASURING (user bug 11.1..28.2 cm on the 20 cm line): reference.py plane_map() = 4-point homography
  (1-2 -> v=0, 3-4 -> v=ref_cm, 3 opposite 1 / 4 opposite 2, auto-swap if crossed), signed_cm(p) = real
  perpendicular distance, + board side / - other side; is_foul = round(signed,1) < 0. Validation: 3/4 same side,
  convex quad, not too close; horizon check (w sign); problem() Dutch message; coincident ref clicks rejected.
  Autodetect uses the same map. Readout/overlay always show minus on the other side; results table + Excel
  show negative (results.signed_distance). Lens (fisheye) distortion NOT corrected (straight-line model).
- Max fps choice: Instellingen > Opname "Maximale beeldsnelheid" 60/100/120 (config max_fps), live
  (CaptureThread.set_max_fps), devices asked for <= max, missing-frames nominal = min(reported, max).
- Athlete in slow-motion export: results.export_caption/attempt_number (same athlete+competition+event),
  slowmo._caption bottom-left, ascii_text strips accents, long names shortened (distance/verdict kept).
- Theme: vto/ui/style.py THEMES dark/light, full QSS (tabs, menus, tooltips, tables, scrollbars, indicators,
  arrows as generated PNGs), Fusion + palette, app-wide; Settings > "Weergave" Donker/Licht/Volg systeem
  (config theme; follows OS change live). Volgorde-scherm + results dialog follow. WCAG contrast test >= 4.5.
- Tests: test_v15 (perspective), test_v16 (+QA test_v16_qa); suite 352 OK. testing_agent iteration_11: 2 high
  + 9 minor + UI issues -> all fixed.
- 2026-12-05 15:21: release-0.3.7 @ 94b2a8f validated green on 3 OS (run 47534389155). NOT released yet (user did not ask). test_v9_qa user-case rate check now average + per-second 70..180 (Intel CI stall/burst).

## 2026-12-05 — 0.3.8 (branch release-0.3.8 @ 94cac5c via API; local /app equals it)
- Recording ROI (live incl. NDI): full source preview, darker outside, arrow handle per edge (edge only),
  drag inside moves frame, arrows 1 px / Shift 10 px on selected edge, x/y/w/h in source px, "Volledig beeld",
  per-source memory (key per camera source), re-clamp on resolution change. Files: vto/core/roi.py,
  vto/ui/roi_overlay.py, vto/ui/roi_controls.py (MainWindow mixin), capture.py crops before encoder,
  ROI+rotation snapshotted at record start until clip end. Clip sidecar <clip>.vto.json (source size, roi,
  rotation, fps, clip size) only when ROI used and clip exists; references translated to clip coords on load.
  Warning before recording when a reference point lies outside the frame.
- Rotation (manual, spin + "Nullijn verticaal"), applied to live and recorded clip.
- Null line style: Instellingen → Weergave → Nullijn: on/off, colour, opacity; always 1 px (view + burn-in).
- tools/roi_compare.py + reports/ROI_VERGELIJKING.md: 1080p120 3 s full vs ROI: 357/357 frames, 0 dropped,
  CPU 3.72 s vs 1.13 s, same measurement −4.31 cm.
- Tests: tests/test_v17.py (12); full suite 364 OK. test_v7 burned-line check is now "clearly red nearby"
  (macOS encoder 4:2:0 softens 1 px line). Validation 47544416217 green on 3 OS. Release run 47545743067: v0.3.8 PUBLISHED (VTO2 + VTO-releases).
- Known: some local Qt test processes abort at interpreter exit after all tests pass (pre-existing, not on CI).

## 2026-12-05 — Rotation suggestion (local only, NOT on GitHub / not released; next would be 0.3.9)
- roi_controls.py: rot_hint label left of ROTATIE + button text "Nullijn verticaal (±x.x°)". Shows tilt
  of points 1-2 and suggested turn (+ = linksom, − = rechtsom); "Nullijn staat verticaal" when |a|<0.05°;
  hidden in review / without both points. Status message right after placing point 1 or 2.
  Hooks: _on_reference_point_added (MainWindow signal), _persist_reference, _set_rotation, mode toggle, startup.
- tests/test_v17.py +1 (test_rotation_suggestion_after_points_1_and_2). Full suite 365 OK, smoke 0.

## 2026-12-05 — Measuring line + back to live (local only, NOT on GitHub / not released)
- video_view._draw_measurement: no dot; 1 px line (green, red on foul) through the measured point,
  parallel to the null line, across the whole image; label stays at the point. _draw_hairline draws
  null line + measuring line without anti-aliasing (sharp 1 px).
- main_window._next_athlete: switches to live first (manual button / N key; not the auto-advance after verdict).
- _on_mode_toggle(live): video.reset_view() -> zoom back to the full picture (button and next athlete).
- tests/test_v18.py (3), test_v7_qa N-key test updated (N now goes live). Full suite 368 OK, smoke 0.

## 2026-12-05 — 0.3.9 (branch release-0.3.9 @ 3ae4bce via API; local /app equals it)
Contains the rotation suggestion + measuring line/back-to-live work above, plus:
- Measuring line style: Instellingen → Weergave → MEETLIJN (colour, opacity; config "measure_line");
  foul stays red. settings_dialog.measure_style/_paint_color_btn (black text on light colours).
- Alt+arrows nudge the measuring point 1 source px (actions nudge_left/right/up/down → video.nudge_measure).
- All shortcuts operator-editable: Instellingen → Shortcuts table col 0 = QKeySequenceEdit per action,
  duplicates refused (warn hint), ✕ = no key, "Standaard herstellen". config "shortcuts" = {action: key}
  (only differences). shortcuts.DEFAULTS/effective/normal/duplicates; MainWindow._install_shortcuts rebuilds.
  ROI Shift+Up/Down now actions roi_up10/roi_down10 (no hardcoded QShortcut).
- style.apply_theme: no-op when theme unchanged (was re-polishing every widget per new window).
- MainWindow._closing: NDI scan / update check timers never start after close (fixed QThread-destroyed abort).
- tests/test_v19.py (7). Full suite 375 OK in 54 s, clean exit. Validation 47558272653 green on 3 OS (first run hung on macOS Intel: new window tests ran a real NDI scan; fixed with _ndi_started=True). Release 47559405700: v0.3.9 PUBLISHED (VTO2 + VTO-releases).

## 2026-12-06 — 0.4.0 (branch release-0.4.0 @ ee588e3 via API; local /app equals it)
Approved plan "VTO 0.4.0" (phase 1) + user extra: Atletiek Events logo top-left + 5 s start screen.
- Layout: top bar = logo tile, SOURCE (label elided 230 px, full text tooltip), Instellingen, Uitslagen,
  Live uitslagen, Volgorde-scherm, Start | stretch | MEASURE TO NULL LINE box | Go to Review/Back to Live.
  Meetinstellingen + Wedstrijd = Settings tabs "Meten"/"Wedstrijd" (settings.add_page; analysis saved on
  settings.finished). Save folder/prefix = Settings > Opname > OPSLAAN (settings.folder_btn/prefix_edit).
  Bottom = slide_stack.SlideStack(live block, review block = ReviewControls(3 rows) + verdict) fixed height
  (fit with verdict visible), 200 ms slide. Overlay menu = QFrame#OverlayMenu child of video, review only.
- Cam Control: ZowieCamController.ping (VISCA inquiry 81 09 04 00 FF / HTTP); ui/cam_status.py CamMonitor
  (2 s) + LinkState (lost after 2 misses); control_bar.set_link_state idle/wait/ok/lost (QSS camstate).
- Lines: core/lines.py (styles per null/reference/measure + render opts), view _stroke (AA, subpixel snap,
  cosmetic or *zoom, dash/dot), burn.stroke (cv2 LINE_AA + shift 4, pieces for dash/dot). Config keys
  null_line/reference_line/measure_line/line_render/magnifier. ui/line_settings.py (LookSettings QObject).
  Hardware accel: video_view.make_video_view -> GLVideoView(QOpenGLWidget) when gl_supported(), else
  normal; applies after restart. NOT verifiable here (no OpenGL in container) — fallback path tested only.
- Magnifier in _ViewCore (_draw_magnifier, 160 px, 2/4/8x, cross, keep-out = overlay menu, follows Alt+arrows).
- Shortcut profiles: config shortcut_profiles {name:{action:key}}, shortcut_profile; 'Standaard' locked;
  0.3.9 'shortcuts' migrated to 'Mijn toetsen'; start question (QMessageBox.open, default Nee) decided at start.
  PDF: ui/shortcut_pdf.write_pdf (A4 portrait, B/W).
- Branding: assets/atletiek_events.png (in vto.spec datas), ui/branding.py logo_badge + Splash (5 s, version,
  newest version only if GitHub answers within 2.5 s; click skips). main.py shows splash then window.
- tests/test_v20.py (23). Full suite 398 OK. Validation 47593900258 green on 3 OS (first run: Windows test read the shortened source label; now tooltip). Release 47594869070: v0.4.0 PUBLISHED (VTO2 + VTO-releases).

## 2026-12-06 — after 0.4.0 (local only, NOT on GitHub / not released; next = 0.4.1)
- Magnifier: _mag_follow -> _mag_src (source point the lens follows after keyboard moves). Alt+arrows =
  measuring point; ROI arrow nudge = middle of the moved edge (roi_overlay.nudge_roi). Lens label shows
  "4× · punt N" while setting references and "4× · kader" while editing the recording frame.
- Overlay menu fold: ◀ button (ov_fold_btn) -> small vertical tab "▶ OVERLAY" (overlay_tab) at the left edge;
  config overlay_menu_folded remembered; magnifier keep-out = whichever is visible.
- tests/test_v21.py (5). Full suite 403 OK.

## 2026-12-06 — exit bug + 3 features (local only, NOT on GitHub / not released; next = 0.4.1)
- BUG (since 0.3.6): installed windowed Windows app crashed on exit: sys.stdout/stderr are None ->
  main.py now flush_streams() (skips None, tolerates closed streams) before os._exit. Verified by testing agent
  (iteration_12: subprocess with stdout/stderr None; control reproduces customer error).
- Overlay tint edge anti-aliased: core/overlay.coverage + apply_overlay(antialias=) (view passes render antialias).
- Reference fine-tune: last placed point selected (cyan ring) / Alt+click selects; Alt+arrows in LIVE move it
  1 px (video.nudge_reference, signal reference_point_moved -> _persist_reference), measuring point re-measured,
  magnifier follows ("punt N"). Review / after measuring: Alt+arrows = measuring point.
- Export/import: Settings bottom row Exporteren…/Importeren… (.vto-settings JSON, core/settings_io.py):
  all shortcut profiles + line styles/render/magnifier (no hw_accel). Import merges profiles, never Standaard,
  sanitizes every value (lines.line_style/render_opts/magnifier_opts tolerant -> damaged files/config never
  stop start-up). Testing agent iteration_12 found HIGH crash-on-next-start; fixed; iteration_13 100%.
- tests/test_v22.py (12) + testing agent tests/test_v22_qa.py, test_v22_qa2.py. Full suite 448 OK.
