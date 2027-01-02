"""VTO main window: wires sources, live view, recording, the re-callable reference,
distance measurement, overlays, review playback, the Stream Deck jog wheel and the
Cam Control bar together, and persists settings locally.
"""
from __future__ import annotations

import os
import sys
import time
from typing import List, Optional

import numpy as np
from PySide6.QtCore import QPoint, QProcess, QRect, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QStyle,
    QApplication,
    QButtonGroup,
    QColorDialog,
    QComboBox,
    QCompleter,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSlider,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ..config import Config
from ..core.reference import Reference
from ..video.capture import CaptureThread
from ..video.recorder import find_raw, load_clip_frames, missing_frames_warning
from ..video.sources import MAX_FPS_CHOICES
from .control_bar import ZowieCamBar
from .review_controls import ReviewControls
from ..core.results import (FOUL, REASONS, VALID, ResultsStore, athlete_label, context_rows, live_summary,
                            next_in_order)
from ..version import get_version, window_title
from .analysis_dialog import AnalysisDialog
from .competition_dialog import CompetitionDialog
from .live_panel import LivePanel
from .roi_controls import RoiWindowMixin
from .up_next_window import UpNextWindow
from . import shortcuts
from ..core import lines
from ..core.burn import make_burner
from .results_dialog import ResultsDialog
from .settings_dialog import SettingsDialog
from . import style
from .slide_stack import SlideStack
from .calib_controls import VIEW_LABELS, CalibWindowMixin
from .hss_cameras import HssPage, HssWindowMixin
from .video_view import MODE_IDLE, MODE_MEASURE, MODE_SET_REF, gl_supported, make_video_view


class _NdiScanThread(QThread):
    """Runs the NDI discovery off the UI thread. The scan attempt is also what
    triggers the macOS 'Local Network' permission prompt on first launch."""

    finished_scan = Signal(bool, list)  # (runtime_ok, names)

    def __init__(self, timeout: float = 2.5, parent=None, lan_hosts=()):
        super().__init__(parent)
        self._timeout = timeout
        self._lan_hosts = list(lan_hosts)
        self.blocked = False        # macOS denies VTO local network access
        self.error = ""

    def run(self) -> None:
        from ..video import sources

        runtime_ok, names = sources.probe_ndi(self._timeout)
        self.error = sources.last_ndi_error
        if runtime_ok and not names and sys.platform == "darwin":
            from ..system.network import local_network_blocked

            self.blocked = local_network_blocked(self._lan_hosts)
        self.finished_scan.emit(runtime_ok, list(names))


class _CamScanThread(QThread):
    """Finds ZowieCam / PTZ cameras (VISCA + ONVIF) off the UI thread."""

    found = Signal(list)

    def __init__(self, bind_ip: str, broadcast: str, parent=None):
        super().__init__(parent)
        self._bind_ip = bind_ip
        self._broadcast = broadcast

    def run(self) -> None:
        from ..hardware.discovery import discover_cameras

        try:
            self.found.emit(discover_cameras(self._bind_ip, self._broadcast))
        except Exception:  # noqa: BLE001
            self.found.emit([])


class _AutoMeasureThread(QThread):
    """Runs the shoe-tip detection (offline comparison or Gemini) off the UI thread."""

    done = Signal(object, str)  # (point or None, error message)

    def __init__(self, method: str, frame, background, ref: Reference, params: dict, parent=None):
        super().__init__(parent)
        self._method, self._frame, self._bg = method, frame, background
        self._ref, self._params = ref, params

    def run(self) -> None:
        try:
            if self._method == "ai":
                from ..analysis.gemini import locate_shoe_tip

                pt = locate_shoe_tip(self._frame, self._ref, self._params.get("gemini_key", ""),
                                     self._params.get("gemini_model", ""))
            else:
                from ..core.autodetect import find_shoe_tip

                pt = find_shoe_tip(self._frame, self._bg, self._ref,
                                   threshold=int(self._params.get("threshold", 35)),
                                   shadow=bool(self._params.get("shadow_reduction", True)))
            self.done.emit(pt, "")
        except Exception as exc:  # noqa: BLE001
            self.done.emit(None, str(exc))


class _ClipScanThread(QThread):
    """Scans a recorded clip for the take-off frame and the shoe tip in it."""

    done = Signal(object, str)

    def __init__(self, frames, ref: Reference, threshold: int, parent=None, shadow: bool = True):
        super().__init__(parent)
        self._frames, self._ref, self._threshold, self._shadow = frames, ref, threshold, shadow

    def run(self) -> None:
        from ..core.autodetect import scan_clip

        try:
            self.done.emit(scan_clip(self._frames, self._ref, self._threshold, shadow=self._shadow), "")
        except Exception as exc:  # noqa: BLE001
            self.done.emit(None, str(exc))


class _UpdateCheckThread(QThread):
    """Asks GitHub Releases for a newer VTO without blocking the UI."""

    done = Signal(object, str)  # (release dict or None, 'not available' message)

    def run(self) -> None:
        from ..updates import UpdateUnavailable, check_for_update

        try:
            self.done.emit(check_for_update(), "")
        except UpdateUnavailable as exc:
            self.done.emit(None, str(exc))
        except Exception as exc:  # noqa: BLE001
            self.done.emit(None, f"Updatecontrole mislukt: {exc}")


class MainWindow(QMainWindow, RoiWindowMixin, HssWindowMixin, CalibWindowMixin):
    _interp_ready = Signal(int)     # worker thread -> GUI: virtual frame computed
    _interp_notice = Signal(str)
    closing = Signal()              # the window is closing: VTO ends (main.py quits + exit watchdog)

    def __init__(self, config: Optional[Config] = None, ndi_ip: str = ""):
        super().__init__()
        self.setWindowTitle(window_title())
        self.resize(1280, 820)

        self.config = config or Config()
        style.apply_theme(self.config.get("theme", style.DEFAULT_THEME))
        try:                                    # 'Volg systeem': follow a live OS dark/light switch
            QGuiApplication.styleHints().colorSchemeChanged.connect(
                lambda _s: self.config.get("theme") == "system" and self._on_theme_changed("system"))
        except (AttributeError, RuntimeError):
            pass
        self.capture: Optional[CaptureThread] = None
        self.jog = None
        self._ndi_scan: Optional[_NdiScanThread] = None
        self._ndi_started = False
        self._ndi_permission_warned = False
        self._ndi_ip = ndi_ip
        self._applied_adapter = self.config.get("network_adapter", "")
        self._cam_scan: Optional[_CamScanThread] = None
        self._clip_path: Optional[str] = None
        self._empty_frame: Optional[np.ndarray] = None
        self._auto_thread: Optional[_AutoMeasureThread] = None
        self._scan_thread: Optional[_ClipScanThread] = None
        self._update_thread: Optional[_UpdateCheckThread] = None
        self._update_manual = False
        self._current_jump_id: Optional[int] = None
        self._pending_athlete: Optional[dict] = None
        self._last_recorded_id: Optional[int] = None
        self._advanced_jumps: set = set()
        self._auto_stepped = False      # a verdict moved the start list on; next manual step = go live only
        self.results = ResultsStore(os.path.join(os.path.dirname(self.config.path) or ".", "results.db"))

        self._review_mode = False
        self._clip_frames: List[np.ndarray] = []
        self._clip_fps = 30.0
        self._clip_index = 0                # original frame shown (or the one before an in-between)
        self._virt = 0                      # virtual frame on the interpolation timeline
        self._timeline = None
        self._interp = None
        self._interp_last = 2
        self._rec_timer = QTimer(self)
        self._rec_timer.setInterval(250)
        self._rec_timer.timeout.connect(self._update_rec_badge)
        self._overlay_color_bgr = list(self.config.get("overlay", {}).get("color_bgr", [0, 128, 255]))

        self._play_timer = QTimer(self)
        self._play_timer.timeout.connect(self._advance_clip)

        self._migrate_shortcut_profiles()
        self._build_ui()
        self.review.interp_changed.connect(self._on_interp_factor)
        self.review.method_changed.connect(lambda _m: self._setup_interp())
        self.review.prepare_requested.connect(self._prepare_fragment)
        self.review.compare_changed.connect(self._update_compare)
        self.review.export_requested.connect(self._export_slowmo)
        self._restore_settings()
        self._ask_keys_on_show = self.settings.active_profile() != shortcuts.STANDARD
        self._refresh_calib_page()
        self._build_menu()
        self._install_shortcuts()

    # ===================================================================== UI
    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("Root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(14, 14, 14, 10)
        layout.setSpacing(10)

        layout.addWidget(self._build_source_bar())

        self.camera_bar = ZowieCamBar()
        self.camera_bar.connect_requested.connect(self._on_camera_connect)
        self.camera_bar.discover_requested.connect(self._discover_cameras)
        self.camera_bar.shutter_changed.connect(lambda v: self._cam_call("set_shutter", v))
        self.camera_bar.gain_changed.connect(lambda v: self._cam_call("set_gain", v))
        self.camera_bar.exposure_changed.connect(lambda v: self._cam_call("set_exposure", v))
        self.camera_bar.white_balance_changed.connect(lambda v: self._cam_call("set_white_balance", v))
        self.camera_bar.gamma_changed.connect(lambda v: self._cam_call("set_gamma", v))
        self.camera_bar.noise_reduction_changed.connect(lambda v: self._cam_call("set_noise_reduction", v))
        self.camera = None
        from .cam_status import LinkState

        self._cam_link = LinkState()
        self.camera_bar.set_link_state("idle")
        layout.addWidget(self.camera_bar)

        self.video, self._hw_active = make_video_view(lines.render_opts(self.config.get("line_render"))["hw_accel"])
        self.video.reference_point_added.connect(self._on_reference_point_added)
        self.video.reference_point_moved.connect(lambda _i: self._persist_reference())
        self.video.reference_complete.connect(self._persist_reference)
        self.video.measured.connect(self._on_measured)
        self.video.status.connect(self._set_status)
        self.video.step_requested.connect(self._on_scroll_step)
        self.live_panel = LivePanel()
        middle = QHBoxLayout()
        middle.setSpacing(10)
        self.banner = QLabel("")
        self.banner.setWordWrap(True)
        self.banner.setVisible(False)
        self.banner.setStyleSheet("background:#ff8c00;color:#111;font-weight:600;padding:6px 10px;")
        self._banner_timer = QTimer(self)
        self._banner_timer.setSingleShot(True)
        self._banner_timer.timeout.connect(lambda: self.banner.setVisible(False))
        middle.addWidget(self.banner)
        middle.addWidget(self.video, 1)
        middle.addWidget(self.live_panel)
        layout.addLayout(middle, 1)

        self._build_overlay_menu()
        live_block = self._build_controls()

        self.review = ReviewControls()
        self.review.play_toggled.connect(self._on_play_toggled)
        self.review.step.connect(self._step_clip)
        self.review.speed_changed.connect(self._on_speed_changed)
        self.review.seek.connect(self._seek_clip)
        review_block = QWidget()
        review_block.setObjectName("review-block")
        rb = QVBoxLayout(review_block)
        rb.setContentsMargins(0, 0, 0, 0)
        rb.setSpacing(6)
        rb.addWidget(self.review)
        rb.addWidget(self._build_verdict_panel())
        rb.addStretch(1)
        self.bottom = SlideStack(live_block, review_block)
        self.verdict_panel.setVisible(True)          # fixed height includes the Uitslag row
        self.bottom.fit()
        self.verdict_panel.setVisible(False)
        layout.addWidget(self.bottom)

        self.status_label = QLabel("Ready. Select a video source and press Start.")
        self.status_label.setObjectName("StatusBar")
        layout.addWidget(self.status_label)

    def _build_source_bar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("Panel")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(10)

        from .branding import logo_badge

        self.logo = logo_badge(52)
        lay.addWidget(self.logo)
        title = QLabel("SOURCE")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)

        self.active_source_label = QLabel("—")
        self.active_source_label.setObjectName("Readout")
        self.active_source_label.setFixedWidth(self.SOURCE_LABEL_W)
        lay.addWidget(self.active_source_label)
        self.hss_combo = QComboBox()
        self.hss_combo.setObjectName("hss-camera-combo")
        self.hss_combo.setToolTip("Hink-stap-sprong: kies de camera (instellen in Instellingen → HSS-camera's).")
        self.hss_combo.setMinimumWidth(170)
        self.hss_combo.activated.connect(self._on_hss_picked)
        self.hss_combo.setVisible(False)
        lay.addWidget(self.hss_combo)

        # The source + network controls now live in the settings window.
        self.settings = SettingsDialog(self)
        self.source_type = self.settings.source_type
        self.device_index = self.settings.device_index
        self.rtsp_url = self.settings.rtsp_url
        self.ndi_combo = self.settings.ndi_combo
        self.ndi_refresh = self.settings.ndi_refresh
        self.settings.refresh_ndi.connect(self._refresh_ndi)
        self.settings.source_changed.connect(self._update_active_source_label)
        self.settings.mirror.toggled.connect(self._on_mirror_toggled)
        self.settings.clip_changed.connect(self._on_clip_changed)
        self.settings.max_fps_changed.connect(self._on_max_fps_changed)
        self.settings.theme_changed.connect(self._on_theme_changed)
        self.settings.line_style_changed.connect(self._on_line_style_changed)
        self.settings.render_changed.connect(self._on_render_changed)
        self.settings.magnifier_changed.connect(self._on_magnifier_changed)
        self.settings.shortcuts_changed.connect(self._on_shortcuts_changed)
        self.settings.profiles_changed.connect(self._on_profiles_changed)
        self.settings.export_requested.connect(self._export_settings)
        self.settings.import_requested.connect(self._import_settings)
        self.settings.interp_changed.connect(self._on_interp_settings)
        self.settings.fi_clear.clicked.connect(self._clear_interp_cache)
        self._interp_ready.connect(self._on_interp_ready)
        self._interp_notice.connect(self._set_status)
        self.settings.ndi_ip.editingFinished.connect(self._on_ndi_ip_changed)
        self.source_type.currentIndexChanged.connect(self._on_source_type_changed)

        self.settings_btn = QPushButton("Instellingen")
        self.settings_btn.setToolTip("Netwerkkaart en videobron kiezen.")
        self.settings_btn.clicked.connect(self._open_settings)
        lay.addWidget(self.settings_btn)

        self.analysis = AnalysisDialog(self)
        self.foul_check = self.analysis.foul_check
        self.foul_check.toggled.connect(self._on_foul_toggle)
        self.analysis.accepted.connect(self._persist_analysis)
        self.analysis.rejected.connect(self._persist_analysis)
        self.settings.add_page(self.analysis, "Meten")
        self.settings.finished.connect(lambda _r: self._persist_analysis())

        self.competition = CompetitionDialog(self)
        self.competition.athletes_loaded.connect(self._on_athletes_loaded)
        self.competition.link_toggled.connect(self._on_link_toggled)
        self.competition.refresh_requested.connect(self._refresh_startlist)
        self.settings.add_page(self.competition, "Wedstrijd")
        self._calib_setup()
        self.hss_page = HssPage()
        self.hss_page.assign_requested.connect(self._hss_assign)
        self.hss_page.clear_requested.connect(self._hss_clear)
        self.hss_page.name_changed.connect(self._hss_rename)
        self.settings.add_page(self.hss_page, "HSS-camera's")
        self.folder_btn = self.settings.folder_btn
        self.folder_btn.clicked.connect(self._choose_folder)
        self.prefix_edit = self.settings.prefix_edit
        self.prefix_edit.setText(self.config.get("name_prefix", "VTO_sprong"))
        self.prefix_edit.editingFinished.connect(self._persist_save_settings)

        self.results_dialog = ResultsDialog(self.results, lambda: self.config.get("save_folder", ""), self)
        self.results_dialog.open_clip.connect(self._open_clip_from_results)
        self.results_dialog.changed.connect(self._refresh_live)
        self.results_btn = QPushButton("Uitslagen")
        self.results_btn.clicked.connect(lambda: self._show_dialog(self.results_dialog))
        lay.addWidget(self.results_btn)
        self.live_btn = QPushButton("Live uitslagen")
        self.live_btn.setObjectName("LiveToggle")
        self.live_btn.setCheckable(True)
        self.live_btn.setToolTip("Zijpaneel met beste geldige afzet en overtredingen per atleet tonen of verbergen.")
        self.live_btn.setStyleSheet("QPushButton#LiveToggle:checked{background:#00e0a4;color:#0b0d10;}")
        self.live_btn.toggled.connect(self._on_live_toggled)
        lay.addWidget(self.live_btn)
        self.up_next = UpNextWindow()
        self.up_next_btn = QPushButton("Volgorde-scherm")
        self.up_next_btn.setToolTip("Groot scherm 'Nu aan de beurt / Volgende' voor jury en atleten "
                                    "(volledig scherm op een tweede monitor).")
        self.up_next_btn.clicked.connect(self._open_up_next)
        lay.addWidget(self.up_next_btn)
        self.start_btn = QPushButton("Start")
        self.start_btn.clicked.connect(self._toggle_capture)
        lay.addWidget(self.start_btn)
        lay.addStretch(1)
        lay.addWidget(self._build_measure_box())
        self.mode_btn = QPushButton("Go to Review")
        self.mode_btn.setCheckable(True)
        self.mode_btn.setEnabled(False)
        self.mode_btn.toggled.connect(self._on_mode_toggle)
        lay.addWidget(self.mode_btn)

        self._on_source_type_changed(0)
        return bar

    SOURCE_LABEL_W = 230

    def _build_measure_box(self) -> QWidget:
        """'Measure to null line' in the top bar: works in Live and Review."""
        box = QWidget()
        box.setObjectName("measure-box")
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        meas_title = QLabel("MEASURE TO NULL LINE")
        meas_title.setObjectName("SectionTitle")
        self.measure_btn = QPushButton("Measure")
        self.measure_btn.setCheckable(True)
        self.measure_btn.toggled.connect(self._on_measure_toggle)
        self.readout = QLabel("— cm")
        self.readout.setObjectName("Readout")
        self.readout.setMinimumWidth(90)
        self.auto_btn = QPushButton("Auto-meten")
        self.auto_btn.setToolTip("VTO zoekt zelf het voorste punt van de schoen in dit frame.")
        self.auto_btn.clicked.connect(self._auto_measure)
        self.empty_btn = QPushButton("Leeg beeld")
        self.empty_btn.setToolTip("Gebruik het huidige frame (niemand op de plank) als vergelijkingsbeeld.")
        self.empty_btn.clicked.connect(self._set_empty_frame)
        for w in (meas_title, self.measure_btn, self.readout, self.auto_btn, self.empty_btn):
            row.addWidget(w)
        return box

    def _build_overlay_menu(self) -> None:
        """Review only: vertical, semi-transparent column over the left of the picture."""
        self.overlay_menu = QFrame(self.video)
        self.overlay_menu.setObjectName("OverlayMenu")
        col = QVBoxLayout(self.overlay_menu)
        col.setContentsMargins(10, 10, 10, 10)
        col.setSpacing(8)
        self.ov_toggle = QPushButton("OVERLAY")
        self.ov_toggle.setObjectName("OverlayToggle")
        self.ov_toggle.setCheckable(True)
        self.ov_toggle.setToolTip("Overlay aan of uit.")
        self.ov_toggle.setStyleSheet("QPushButton#OverlayToggle:checked{background:#00e0a4;color:#0b0d10;"
                                     "font-weight:700;}")
        self.ov_toggle.toggled.connect(self._on_overlay_toggled)
        self.ov_fold_btn = QPushButton("\u25c0")
        self.ov_fold_btn.setObjectName("overlay-fold")
        self.ov_fold_btn.setFixedWidth(30)
        self.ov_fold_btn.setToolTip("Overlay-menu opzij schuiven (het lipje links brengt het terug).")
        self.ov_fold_btn.clicked.connect(lambda: self._fold_overlay_menu(True))
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(self.ov_toggle, 1)
        top.addWidget(self.ov_fold_btn)
        col.addLayout(top)
        self.ov_group = QButtonGroup(self)
        self.ov_front = QRadioButton("In front")
        self.ov_behind = QRadioButton("Behind")
        self.ov_front.setChecked(True)
        for i, rb in enumerate((self.ov_front, self.ov_behind)):
            self.ov_group.addButton(rb, i)
            col.addWidget(rb)
        self.ov_group.idToggled.connect(lambda _id, on: self._apply_overlay() if on else None)
        self.color_btn = QPushButton("Colour")
        self.color_btn.clicked.connect(self._pick_overlay_color)
        col.addWidget(self.color_btn)
        col.addWidget(QLabel("Opacity"))
        self.alpha_slider = QSlider(Qt.Horizontal)
        self.alpha_slider.setFixedWidth(130)
        self.alpha_slider.setRange(0, 100)
        self.alpha_slider.setValue(int(self.config.get("overlay", {}).get("alpha", 0.35) * 100))
        self.alpha_slider.valueChanged.connect(self._apply_overlay)
        col.addWidget(self.alpha_slider)
        self.flip_btn = QPushButton("Flip side")
        self.flip_btn.setToolTip("Swap which side counts as 'in front' if the overlay lands on the wrong side.")
        self.flip_btn.clicked.connect(self._flip_overlay_side)
        col.addWidget(self.flip_btn)
        sep = QFrame()
        sep.setFrameShape(QFrame.HLine)
        sep.setObjectName("Separator")
        col.addWidget(sep)
        ref_title = QLabel("REFERENTIE")
        ref_title.setObjectName("SectionTitle")
        col.addWidget(ref_title)
        self.ov_ref_btn = QPushButton("Opnieuw zetten")
        self.ov_ref_btn.setToolTip("De 4 referentiepunten opnieuw aanklikken, alleen voor deze sprong.")
        self.ov_ref_btn.clicked.connect(self._begin_clip_reference)
        col.addWidget(self.ov_ref_btn)
        self.ov_ref_reset = QPushButton("Camera-referentie")
        self.ov_ref_reset.setToolTip("Terug naar de referentie van de camera voor deze sprong.")
        self.ov_ref_reset.clicked.connect(self._reset_clip_reference)
        col.addWidget(self.ov_ref_reset)
        self.ov_ref_state = QLabel("")
        self.ov_ref_state.setObjectName("Hint")
        col.addWidget(self.ov_ref_state)
        self.ov_reanalyse = QPushButton("Heranalyse")
        self.ov_reanalyse.setToolTip("Deze sprong opnieuw corrigeren met de huidige kalibratie (uitdrukkelijk, "
                                     "het origineel blijft bewaard).")
        self.ov_reanalyse.clicked.connect(self._reanalyse_clip)
        col.addWidget(self.ov_reanalyse)
        view_title = QLabel("WEERGAVE")
        view_title.setObjectName("SectionTitle")
        col.addWidget(view_title)
        self.view_combo = QComboBox()
        self.view_combo.setObjectName("view-mode-combo")
        self.view_combo.addItems([t for _k, t in VIEW_LABELS])
        self.view_combo.currentIndexChanged.connect(self._on_view_mode)
        col.addWidget(self.view_combo)
        self.overlay_menu.adjustSize()
        self.overlay_menu.move(12, 48)
        self.overlay_menu.setVisible(False)
        # Folded away: only a small tab at the left edge of the picture.
        self.overlay_tab = QPushButton("\u25b6\nO\nV\nE\nR\nL\nA\nY", self.video)
        self.overlay_tab.setObjectName("OverlayTab")
        self.overlay_tab.setToolTip("Overlay-menu terughalen.")
        self.overlay_tab.setStyleSheet("QPushButton#OverlayTab { padding: 6px 4px; font-size: 10px; font-weight: 700; "
                                       "border-top-left-radius: 0; border-bottom-left-radius: 0; }")
        self.overlay_tab.setFixedWidth(24)
        self.overlay_tab.adjustSize()
        self.overlay_tab.move(0, 48)
        self.overlay_tab.clicked.connect(lambda: self._fold_overlay_menu(False))
        self.overlay_tab.setVisible(False)
        self._overlay_folded = bool(self.config.get("overlay_menu_folded", False))

    def _fold_overlay_menu(self, folded: bool) -> None:
        self._overlay_folded = folded
        self.config.set("overlay_menu_folded", folded)
        self.config.save()
        self._show_overlay_menu(self._review_mode)

    def _show_overlay_menu(self, on: bool) -> None:
        folded = self._overlay_folded
        self.overlay_menu.setVisible(on and not folded)
        self.overlay_tab.setVisible(on and folded)
        shown = self.overlay_tab if folded else self.overlay_menu
        if on:
            shown.raise_()
        self.video.set_mag_keepout(QRectF(shown.geometry()) if on else None)

    def _open_settings_page(self, page) -> None:
        self.settings.tabs.setCurrentWidget(page)
        self._open_settings()

    def _open_settings(self) -> None:
        self.settings.show()
        self.settings.raise_()
        self.settings.activateWindow()

    def _update_active_source_label(self) -> None:
        idx = self.source_type.currentIndex()
        if idx == 0:
            m = self.settings.capture_mode()
            txt = (f"Capture #{self.device_index.value()} \u00b7 {m['width']}\u00d7{m['height']} @ "
                   f"{min(int(m['fps']), self._max_fps())} fps")
            if self.capture is not None and getattr(self, "_live_stats", ""):
                txt = f"Capture #{self.device_index.value()} \u00b7 {self._live_stats}"
        elif idx == 1:
            url = self.rtsp_url.text().strip()
            txt = f"RTSP: {url}" if url else "RTSP: (geen adres)"
        else:
            name = self._selected_ndi_name()
            txt = f"NDI: {name}" if name else "NDI: (geen bron gekozen)"
        fm = self.active_source_label.fontMetrics()
        self.active_source_label.setText(fm.elidedText(txt, Qt.ElideRight, self.SOURCE_LABEL_W - 8))
        self.active_source_label.setToolTip(txt)

    def _build_controls(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("Panel")
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(14, 12, 14, 12)
        outer.setSpacing(12)

        # ---- row A: record / reference / measure / mode --------------------
        row_a = QHBoxLayout()
        row_a.setSpacing(18)

        ath_box = QVBoxLayout()
        ath_title = QLabel("ATLEET")
        ath_title.setObjectName("SectionTitle")
        self.athlete_combo = QComboBox()
        self.athlete_combo.setEditable(True)
        self.athlete_combo.setInsertPolicy(QComboBox.NoInsert)
        self.athlete_combo.setMinimumWidth(240)
        self.athlete_combo.completer().setFilterMode(Qt.MatchContains)
        self.athlete_combo.completer().setCompletionMode(QCompleter.PopupCompletion)
        self.athlete_combo.activated.connect(self._on_athlete_picked)
        self.athlete_combo.editTextChanged.connect(lambda _t: self._refresh_up_next())
        ath_head = QHBoxLayout()
        ath_head.addWidget(ath_title)
        ath_head.addStretch(1)
        self.round_label = QLabel("")
        self.round_label.setObjectName("SectionTitle")
        self.round_label.setObjectName("Good")
        ath_head.addWidget(self.round_label)
        self.refresh_list_btn = QPushButton()
        self.refresh_list_btn.setIcon(self.style().standardIcon(QStyle.StandardPixmap.SP_BrowserReload))
        self.refresh_list_btn.setObjectName("startlist-refresh-btn")
        self.refresh_list_btn.setToolTip("Startlijst vernieuwen: toont laattijdige inschrijvingen en afmeldingen.")
        self.refresh_list_btn.setFixedWidth(34)
        self.refresh_list_btn.clicked.connect(self._refresh_startlist)
        ath_head.addWidget(self.refresh_list_btn)
        ath_box.addLayout(ath_head)
        ath_box.addWidget(self.athlete_combo)
        row_a.addLayout(ath_box)

        self.record_btn = QPushButton("\u25cf REC  (3s + 5s)")
        self.record_btn.setObjectName("Record")
        self.record_btn.setEnabled(False)
        self.record_btn.clicked.connect(self._on_record)
        row_a.addWidget(self.record_btn)

        row_a.addWidget(self._vsep())

        self.ref_btn = QPushButton("Reference \u25be")
        self.ref_btn.setToolTip("Nullijn + 20 cm-referentie zetten of wissen.")
        self.ref_btn.clicked.connect(self._open_reference_popup)
        row_a.addWidget(self.ref_btn)
        self._build_reference_popup()

        row_a.addWidget(self._vsep())

        photo_box = QVBoxLayout()
        photo_title = QLabel("FOTO")
        photo_title.setObjectName("SectionTitle")
        photo_row = QHBoxLayout()
        self.photo_view_btn = QPushButton("Zoals getoond")
        self.photo_view_btn.setToolTip("Bewaar precies wat je ziet (met zoom, nullijn en meting).")
        self.photo_view_btn.clicked.connect(lambda: self._save_photo(full=False))
        self.photo_full_btn = QPushButton("Volledig beeld")
        self.photo_full_btn.setToolTip("Bewaar het hele beeld met nullijn en meting, ook als je bent ingezoomd.")
        self.photo_full_btn.clicked.connect(lambda: self._save_photo(full=True))
        photo_row.addWidget(self.photo_view_btn)
        photo_row.addWidget(self.photo_full_btn)
        photo_box.addWidget(photo_title)
        photo_box.addLayout(photo_row)
        row_a.addLayout(photo_box)
        row_a.addStretch(1)
        outer.addLayout(row_a)
        outer.addWidget(self._build_roi_bar())

        outer.addStretch(1)
        self._update_color_swatch()
        return panel

    def _vsep(self) -> QFrame:
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        sep.setObjectName("Separator")
        return sep

    def _build_menu(self) -> None:
        menu = self.menuBar().addMenu("Devices")
        act = QAction("Connect Stream Deck jog wheel", self)
        act.triggered.connect(self._connect_streamdeck)
        menu.addAction(act)
        ndi_act = QAction("Find NDI sources", self)
        ndi_act.triggered.connect(self._refresh_ndi)
        menu.addAction(ndi_act)

        help_menu = self.menuBar().addMenu("Help")
        upd = QAction("Controleren op updates…", self)
        upd.triggered.connect(lambda: self._check_updates(manual=True))
        help_menu.addAction(upd)
        about = QAction("Over VTO", self)
        about.triggered.connect(self._show_about)
        help_menu.addAction(about)

    # ============================================================ settings io
    def _restore_settings(self) -> None:
        src = self.config.get("source", {})
        self._apply_source_config(src)
        self.settings.set_max_fps(self._max_fps())
        self.settings.set_theme(self.config.get("theme", style.DEFAULT_THEME))
        self._apply_look_settings()
        self.settings.set_profiles(self.config.get("shortcut_profiles") or {},
                                   self.config.get("shortcut_profile") or shortcuts.STANDARD)
        self.settings.set_clip_durations(float(self.config.get("pre_seconds", 3.0)),
                                         float(self.config.get("post_seconds", 5.0)))
        self._update_record_label()
        self.settings.set_interp(self.config.get("interpolation", {}))
        self._interp_last = int(self.settings.interp()["factor"])
        self._apply_interp_enabled()

        adapter = self.config.get("network_adapter", "")
        if adapter:
            i = self.settings.net_combo.findData(adapter)
            if i >= 0:
                self.settings.net_combo.setCurrentIndex(i)

        ref = Reference.from_dict(self.config.get("reference"))
        self.video.set_reference(ref)
        self._update_rotation_hint()

        cam = self.config.get("camera", {})
        self.camera_bar.set_host(cam.get("host", ""), cam.get("protocol", "visca-udp"))

        folder = self.config.get("save_folder", "")
        if folder:
            self.settings.set_save_folder(folder)

        ov = self.config.get("overlay", {})
        side = ov.get("side")
        # Read 'enabled' first: checking the radio below persists the overlay section.
        enabled = bool(ov.get("enabled", side in ("front", "behind")))
        (self.ov_behind if side == "behind" else self.ov_front).setChecked(True)
        self.ov_toggle.blockSignals(True)
        self.ov_toggle.setChecked(enabled)
        self.ov_toggle.blockSignals(False)
        self._on_overlay_toggled(self.ov_toggle.isChecked())
        self._update_active_source_label()

        self.analysis.load(self.config.get("auto_measure", {}))
        self.analysis.set_preview_provider(self._preview_data)
        self.competition.load(self.config.get("atletieknu", {}))
        self._apply_athlete_mode()
        self.live_btn.setChecked(bool(self.config.get("live_panel", True)))
        self._on_live_toggled(self.live_btn.isChecked())
        self.hss_page.set_slots(self._hss_slots())
        self._refresh_hss_combo()
        self.foul_check.setChecked(bool(self.config.get("foul_alert", True)))
        self._apply_foul_alert()
        self.analysis.auto_verdict.toggled.connect(lambda _c: (self._persist_analysis(), self._apply_foul_alert()))
        # Only user changes (not the restore above) trigger the restart prompt.
        self.settings.net_combo.activated.connect(self._on_adapter_chosen)

    def _persist_reference(self) -> None:
        if self._review_mode and self._clip_path:
            self._save_clip_reference()                  # review: only this jump, camera unchanged
            return
        self.config.set("reference", self._reference_for_config())
        self._save_hss_reference()
        self.config.save()
        self._update_record_enabled()
        self._update_roi_label()
        self._update_rotation_hint()

    def _apply_source_config(self, src: dict) -> None:
        """Put a stored source (config 'source' format) into the source widgets."""
        self.source_type.setCurrentIndex({"device": 0, "rtsp": 1, "ndi": 2}.get(src.get("type", "device"), 0))
        self.device_index.setValue(int(src.get("index", 0)))
        self.settings.set_capture_mode(src)
        self.rtsp_url.setText(src.get("url", ""))
        self.settings.ndi_ip.setText(src.get("ndi_ip", ""))
        self.settings.mirror.setChecked(bool(src.get("mirror", False)))
        name = src.get("ndi_name")
        if name:
            if self.ndi_combo.findText(name) < 0:
                self.ndi_combo.addItem(name)
            self.ndi_combo.setCurrentText(name)

    def _source_config(self) -> dict:
        spec = self._current_source_spec()
        return {
            "type": spec.get("type"),
            "index": self.device_index.value(),
            "url": spec.get("url", self.rtsp_url.text().strip()),
            "ndi_name": self._selected_ndi_name(),
            "ndi_ip": self.settings.ndi_ip.text().strip(),
            "mirror": self.settings.mirror.isChecked(),
            **self.settings.capture_mode(),
        }

    def _persist_save_settings(self) -> None:
        self.config.set("name_prefix", self.prefix_edit.text().strip() or "VTO_sprong")
        self.config.save()

    # ================================================================ sources
    def _on_ndi_ip_changed(self) -> None:
        """A new camera IP: search again right away (also saves it)."""
        if self.settings.ndi_ip.text().strip() != self.config.get("source", {}).get("ndi_ip", ""):
            self._start_ndi_scan()

    def _on_mirror_toggled(self, on: bool) -> None:
        if self.capture is not None:
            self.capture.mirror = on            # takes effect on the next frame
        src = dict(self.config.get("source", {}))
        src["mirror"] = on
        self.config.set("source", src)
        self.config.save()

    def _on_source_type_changed(self, idx: int) -> None:
        # Widget visibility is handled by the settings dialog; here we only refresh
        # the compact active-source label on the main screen.
        self._update_active_source_label()

    def _current_source_spec(self) -> dict:
        idx = self.source_type.currentIndex()
        mirror = self.settings.mirror.isChecked()
        if idx == 0:
            return {"type": "device", "index": self.device_index.value(), "mirror": mirror,
                    **self.settings.capture_mode()}
        if idx == 1:
            from ..video.streamcheck import normalize_stream_url

            return {"type": "rtsp", "url": normalize_stream_url(self.rtsp_url.text()), "mirror": mirror}
        from ..video import sources

        sources.set_ndi_extra_ips(self.settings.ndi_ip.text())
        return {"type": "ndi", "name": self._selected_ndi_name(), "mirror": mirror}

    _NDI_PLACEHOLDERS = {"Zoeken naar NDI-bronnen…", "Geen NDI-bronnen gevonden"}

    def _selected_ndi_name(self) -> str:
        name = self.ndi_combo.currentText().strip()
        return "" if name in self._NDI_PLACEHOLDERS else name

    def _refresh_ndi(self) -> None:
        self._start_ndi_scan()

    def _start_ndi_scan(self) -> None:
        """Kick off a background NDI discovery. On first launch this scan is what
        makes macOS show the 'Local Network' permission prompt."""
        if getattr(self, "_closing", False):     # timer fired after close: no thread on a closed window
            return
        if self._ndi_scan is not None and self._ndi_scan.isRunning():
            return
        self._remembered_ndi = self.ndi_combo.currentText().strip()
        self.ndi_combo.clear()
        self.ndi_combo.addItem("Zoeken naar NDI-bronnen…")
        self.ndi_combo.setEnabled(False)
        self.ndi_refresh.setEnabled(False)
        where = f"via {self._ndi_ip}" if self._ndi_ip else "op alle netwerken"
        self._set_status(f"Zoeken naar NDI-bronnen {where}…")

        from ..video import sources
        from ..video.streamcheck import _host_port, normalize_stream_url

        sources.set_ndi_extra_ips(self.settings.ndi_ip.text())
        src = dict(self.config.get("source", {}))
        if src.get("ndi_ip", "") != self.settings.ndi_ip.text().strip():
            src["ndi_ip"] = self.settings.ndi_ip.text().strip()
            self.config.set("source", src)
            self.config.save()
        lan = [h for h in (sources.NDI_EXTRA_IPS.split(",")[0] if sources.NDI_EXTRA_IPS else "",
                           _host_port(normalize_stream_url(self.rtsp_url.text()))[0]) if h]
        self._ndi_scan = _NdiScanThread(4.0 if sources.NDI_EXTRA_IPS else 2.5, self, lan_hosts=lan)
        self._ndi_scan.finished_scan.connect(self._on_ndi_found)
        self._ndi_scan.start()

    def _on_ndi_found(self, runtime_ok: bool, names: list) -> None:
        self.ndi_refresh.setEnabled(True)
        self.ndi_combo.setEnabled(True)
        self.ndi_combo.clear()

        # Keep any previously remembered / stored NDI name available.
        remembered = getattr(self, "_remembered_ndi", "") or self.config.get("source", {}).get("ndi_name", "")

        if names:
            self.ndi_combo.addItems(names)
            if remembered and remembered not in names:
                self.ndi_combo.addItem(remembered)
            self._set_status(f"{len(names)} NDI-bron(nen) gevonden.")
            return

        # No sources found.
        self.ndi_combo.addItem("Geen NDI-bronnen gevonden")
        if remembered:
            self.ndi_combo.addItem(remembered)

        if not runtime_ok:
            self._set_status("NDI-runtime niet gevonden — installeer NDI Tools/runtime op deze Mac.")
            return

        scan = self.sender() if isinstance(self.sender(), _NdiScanThread) else self._ndi_scan
        blocked = bool(getattr(scan, "blocked", False))
        error = getattr(scan, "error", "")
        self._set_status("Geen NDI-bronnen gevonden" + (" — macOS blokkeert het lokale netwerk voor VTO."
                                                        if blocked else "."))
        self._maybe_warn_local_network(blocked, error)

    def _maybe_warn_local_network(self, blocked: bool = False, error: str = "") -> None:
        """Explain why no NDI source was found: macOS privacy (measured), or what to try."""
        from ..video.streamcheck import MAC_PERMISSION_HINT

        if self._ndi_permission_warned and not blocked:
            return
        self._ndi_permission_warned = True
        if blocked:
            text = "Er zijn geen NDI-bronnen gevonden.\n\n" + MAC_PERMISSION_HINT
        else:
            text = ("Er zijn geen NDI-bronnen gevonden.\n\n"
                    "Zie je de camera wel in NDI Monitor? Vul dan in Instellingen → Bron het IP-adres "
                    "van de camera in bij 'NDI-camera IP' en kies Vernieuwen. VTO vraagt de camera dan "
                    "rechtstreeks (nodig als het netwerk zoekberichten tegenhoudt).\n\n"
                    "Kies bij Netwerkkaart de kaart waarop de camera zit, of 'Automatisch'.")
            if sys.platform == "darwin":
                text += ("\n\nControleer ook Systeeminstellingen → Privacy en beveiliging → "
                         "Lokaal netwerk → VTO.")
        if error:
            text += f"\n\nTechnische melding: {error}"
        QMessageBox.information(self, "NDI-bronnen", text)

    def _toggle_capture(self) -> None:
        if self.capture is not None:
            self._stop_capture()
            return
        spec = self._current_source_spec()
        self.config.set("source", self._source_config())
        self.config.set("network_adapter", self.settings.selected_adapter())
        self.config.save()
        self._update_active_source_label()
        self.video.reset_view()

        self.capture = CaptureThread(
            spec,
            pre_seconds=float(self.config.get("pre_seconds", 3.0)),
            post_seconds=float(self.config.get("post_seconds", 5.0)),
            max_fps=self._max_fps(),
        )
        self.capture.frame_ready.connect(self._on_live_frame)
        self.capture.calibration_applied.connect(self._on_calibration_applied)
        self._apply_source_geometry()
        self.capture.error.connect(self._on_capture_error)
        self.capture.info.connect(self._set_status)
        self.capture.stats.connect(self._on_capture_stats)
        self.capture.recording_started.connect(self._on_recording_started)
        self.capture.recording_saved.connect(self._on_recording_saved)
        self.capture.recording_failed.connect(self._on_recording_failed)
        self.capture.start()
        self.start_btn.setText("Stop")
        self.record_btn.setEnabled(True)

    def _on_capture_stats(self, fps: float, width: int, height: int) -> None:
        """Real delivered frame rate, so a too-low device mode is visible immediately."""
        self._live_stats = f"{width}\u00d7{height} \u00b7 {fps:.0f} fps"
        if self.source_type.currentIndex() == 0:
            self._update_active_source_label()
        else:
            sep = "  \u00b7  "
            self.active_source_label.setText(self.active_source_label.text().split(sep)[0] + sep + self._live_stats)

    def _stop_capture(self) -> None:
        if self.capture is not None:
            self.capture.stop()
            self.capture.wait(1500)
            self.capture = None
        self._live_stats = ""
        self._update_active_source_label()
        self.start_btn.setText("Start")
        self.record_btn.setEnabled(False)
        self._set_status("Source stopped.")

    def _on_capture_error(self, msg: str) -> None:
        self._set_status(f"Source error: {msg}")
        QMessageBox.warning(self, "Video source error", msg)
        self._stop_capture()

    def _on_live_frame(self, frame: np.ndarray) -> None:
        self._check_roi_for_frame(frame.shape[1], frame.shape[0])
        if not self._review_mode:
            self.video.set_frame(frame)
            if self.video.view_mode() not in ("corr_ov", "corr"):
                self._update_original_view()

    # ================================================================ record
    def _on_record(self) -> None:
        if self.capture is None:
            return
        if self.video.calibrating():
            self._set_status("Eerst de kalibratie afronden of annuleren.")
            return
        folder = self.config.get("save_folder", "")
        if not folder or not os.path.isdir(folder):
            QMessageBox.information(self, "Choose a folder",
                                    "Pick a save folder first (SAVE → Choose folder).")
            return
        from ..core.naming import clip_path, next_sequence_in_folder

        prefix = self.prefix_edit.text().strip() or "VTO_sprong"
        seq = next_sequence_in_folder(folder, prefix)
        path = clip_path(folder, prefix, seq)
        self._pending_athlete = (self._current_athlete(), self._competition_context())
        # Null line, 20 cm line and points 1-4 are burned into every saved clip.
        # ROI: the clip is cropped, so the burned lines use clip coordinates.
        self._warn_reference_outside()
        self.capture.clip_meta = self._recording_calibration_meta()   # calibration version of this jump
        self.capture.start_recording(path, burn=make_burner(
            self._recording_burner_points(), self.settings.line_style("null"), self.settings.line_style("reference"),
            self.settings.look.render()))

    def _on_recording_started(self) -> None:
        self._set_status(f"Opname… ({self.capture.pre_seconds:g} s voor + {self.capture.post_seconds:g} s na)")
        self._rec_end = time.monotonic() + self.capture.post_seconds
        self._set_prop(self.record_btn, "recording", True)
        self._rec_timer.start()
        self._update_rec_badge()

    def _update_rec_badge(self) -> None:
        left = self._rec_end - time.monotonic()
        if left <= 0:
            self._end_rec_badge()
            return
        dot = "\u25cf" if int(time.monotonic() * 2) % 2 == 0 else "  "
        self.video.set_rec_badge(f"{dot} REC  {left:.1f} s")

    def _end_rec_badge(self) -> None:
        self._rec_timer.stop()
        self.video.set_rec_badge(None)
        self._set_prop(self.record_btn, "recording", False)

    def show_banner(self, text: str, ms: int = 12000) -> None:
        self.banner.setText(text)
        self.banner.setVisible(True)
        self._banner_timer.start(ms)

    def _update_record_label(self) -> None:
        pre, post = float(self.config.get("pre_seconds", 3.0)), float(self.config.get("post_seconds", 5.0))
        self.record_btn.setText(f"\u25cf Opnemen (\u2212{pre:g} s / +{post:g} s)")

    @staticmethod
    def _set_prop(widget, name: str, value) -> None:
        """Dynamic style state (QSS [prop=...]) for the current theme."""
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)

    def _on_theme_changed(self, name: str) -> None:
        self.config.set("theme", name)
        self.config.save()
        style.apply_theme(name)
        self.up_next.apply_theme()
        rd = getattr(self, "results_dialog", None)
        if rd is not None and hasattr(rd, "refresh_table"):
            rd.refresh_table()                  # foul rows use the theme colour
        self._refresh_live()                    # foul rows use the theme colour
        self._set_status("Uitstraling: " + {"dark": "donker", "light": "licht"}[style.current()])

    def _on_line_style_changed(self, kind: str, st: dict) -> None:
        self.config.set(lines.CONFIG_KEYS[kind], st)
        self.config.save()
        self.video.set_line_styles({kind: st})

    def _on_render_changed(self, opts: dict) -> None:
        self.config.set("line_render", opts)
        self.config.save()
        self.video.set_line_styles({}, opts)
        self.settings.look.set_hw_status(opts["hw_accel"], self._hw_active, gl_supported())

    def _on_magnifier_changed(self, mag: dict) -> None:
        self.config.set("magnifier", mag)
        self.config.save()
        self.video.set_magnifier(**mag)

    def _apply_look_settings(self) -> None:
        """Lines, drawing options and magnifier from config -> Instellingen + view."""
        for kind, key in lines.CONFIG_KEYS.items():
            self.settings.set_line_style(kind, self.config.get(key) or {})
        render = lines.render_opts(self.config.get("line_render"))
        self.settings.look.set_render(render, self._hw_active, gl_supported())
        self.video.set_line_styles({k: self.settings.line_style(k) for k in lines.KINDS}, render)
        self.settings.look.set_magnifier(self.config.get("magnifier"))
        self.video.set_magnifier(**self.settings.look.magnifier())

    def _export_settings(self, path: str) -> None:
        from ..core import settings_io
        from ..version import get_version

        try:
            settings_io.write(path, self.config, get_version())
        except OSError as exc:
            self.settings.show_io_result(f"Exporteren mislukt: {exc}", False)
            return
        n = len(self.config.get("shortcut_profiles") or {})
        self.settings.show_io_result(f"Ge\u00ebxporteerd: {n} profiel(en) + lijninstellingen \u2192 {os.path.basename(path)}")

    def _import_settings(self, path: str) -> None:
        from ..core import settings_io

        try:
            data = settings_io.read(path)
        except ValueError as exc:
            self.settings.show_io_result(f"Importeren mislukt: {exc}", False)
            return
        try:
            summary = settings_io.apply(self.config, data, shortcuts.STANDARD)
        except OSError as exc:
            self.settings.show_io_result(f"Importeren mislukt: {exc}", False)
            return
        self.settings.set_profiles(self.config.get("shortcut_profiles") or {},
                                   self.config.get("shortcut_profile") or shortcuts.STANDARD)
        self._install_shortcuts()
        self._apply_look_settings()
        self.settings.show_io_result(f"Ge\u00efmporteerd: {summary}.")

    def _migrate_shortcut_profiles(self) -> None:
        """Keys changed in 0.3.9 become the profile 'Mijn toetsen' (once)."""
        profiles = self.config.get("shortcut_profiles")
        if profiles is None:
            custom = self.config.get("shortcuts") or {}
            profiles = {shortcuts.MIGRATED: dict(custom)} if custom else {}
            self.config.set("shortcut_profiles", profiles)
            self.config.set("shortcut_profile", shortcuts.MIGRATED if custom else shortcuts.STANDARD)
        active = self.config.get("shortcut_profile") or shortcuts.STANDARD
        if active not in profiles:
            active = shortcuts.STANDARD
            self.config.set("shortcut_profile", active)
        self.config.set("shortcuts", dict(profiles.get(active, {})))
        self.config.save()

    def _on_profiles_changed(self, profiles: dict, active: str) -> None:
        self.config.set("shortcut_profiles", profiles)
        self.config.set("shortcut_profile", active)
        self.config.save()

    def _ask_standard_keys(self) -> None:
        """At start, with an own profile active: 'Terug naar de standaard sneltoetsen?' (Enter = Nee)."""
        name = self.settings.active_profile()
        box = QMessageBox(QMessageBox.Question, "Sneltoetsen", "Terug naar de standaard sneltoetsen?",
                          QMessageBox.Yes | QMessageBox.No, self)
        box.setInformativeText(f"Nu actief: profiel \u2018{name}\u2019. Kies Ja voor Standaard; je eigen profiel "
                               "blijft bewaard in Instellingen \u2192 Shortcuts.")
        box.button(QMessageBox.Yes).setText("Ja")
        box.button(QMessageBox.No).setText("Nee")
        box.setDefaultButton(QMessageBox.No)
        box.setEscapeButton(QMessageBox.No)
        box.finished.connect(lambda _r: self._on_keys_answer(box.clickedButton() is box.button(QMessageBox.Yes)))
        self._keys_box = box
        box.open()

    def _on_keys_answer(self, standard: bool) -> None:
        if standard:
            self.settings.select_profile(shortcuts.STANDARD)
            self._set_status("Standaard sneltoetsen actief.")

    def _on_shortcuts_changed(self, custom: dict) -> None:
        self.config.set("shortcuts", custom)
        self.config.save()
        self._install_shortcuts()

    def _max_fps(self) -> int:
        try:
            v = int(self.config.get("max_fps", 120))
        except (TypeError, ValueError):
            return 120
        return v if v in MAX_FPS_CHOICES else 120

    def _on_max_fps_changed(self, fps: int) -> None:
        self.config.set("max_fps", int(fps))
        self.config.save()
        self.settings.set_fps_ceiling(fps)
        self._update_active_source_label()
        if self.capture is not None:
            self.capture.set_max_fps(fps)
            spec = self.capture.source_spec if isinstance(self.capture.source_spec, dict) else {}
            at_open = getattr(self.capture, "max_fps_at_open", 0)
            at_open = at_open if isinstance(at_open, (int, float)) and at_open else 120
            asked = min(int(spec.get("fps") or 0), int(at_open))
            msg = f"Maximale beeldsnelheid: {fps} fps"
            if spec.get("type") == "device" and asked and fps > asked:
                msg += " — druk Stop en Start om de camera op deze hogere snelheid te openen."
            self._set_status(msg)

    def _on_clip_changed(self, pre: float, post: float) -> None:
        self.config.set("pre_seconds", pre)
        self.config.set("post_seconds", post)
        self.config.save()
        self._update_record_label()
        if self.capture is not None:
            self.capture.pre_seconds, self.capture.post_seconds = pre, post

    def _on_recording_failed(self, error: str) -> None:
        self._end_rec_badge()
        self._set_status(f"Opname mislukt: {error}")
        QMessageBox.warning(self, "Opname mislukt", error)

    def _on_recording_saved(self, path: str) -> None:
        self._end_rec_badge()
        warning = missing_frames_warning(getattr(self.capture, "last_clip", {}) if self.capture else {})
        if warning:
            self.show_banner(warning)
        self.config.set("sequence", self.config.get("sequence", 1) + 1)
        self.config.save()
        self._set_status(f"Saved {os.path.basename(path)} — opening in review…")
        athlete, context = self._pending_athlete or (self._current_athlete(), self._competition_context())
        self._pending_athlete = None
        self._last_recorded_id = self.results.add_jump(path, athlete, context)
        self._auto_stepped = False
        self._load_clip(path)
        self._refresh_live()
        if self.analysis.values().get("auto_after_record", True):
            self._scan_recorded_clip()

    # ================================================================ review
    def _load_clip(self, path: str) -> None:
        try:
            # Review/measure on the raw copy; the overlay is drawn live on top.
            frames, fps = load_clip_frames(find_raw(path) or path)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Could not open clip", str(exc))
            return
        if not frames:
            return
        self._clip_frames = frames
        self._clip_path = path
        if not self._review_mode:
            self.roi_edit_btn.setChecked(False)
        self.video.set_roi(None)
        if self.video.mode() == MODE_SET_REF:
            self.video.set_mode(MODE_IDLE)
        self._load_clip_calibration(path)
        self.video.set_reference(self._clip_reference(path))     # same physical points in the clip
        self._update_clip_ref_state()
        self._empty_frame = None  # default: first frame of this clip
        self._update_empty_btn()
        row = self.results.by_clip(path)
        self._current_jump_id = row["id"] if row else None
        self.video.clear_measurement()
        self.readout.setText("— cm")
        self._set_prop(self.readout, "state", "")
        self._clip_fps = fps
        self._clip_index = 0
        self.video.reset_view()
        fi = self.settings.interp()
        self.review.blockSignals(True)
        self.review.set_factor(fi["factor"] if fi["enabled"] else 1)
        if fi["enabled"]:
            self._interp_last = int(fi["factor"])
        self.review.set_method(fi["method"])
        self.review.blockSignals(False)
        self._setup_interp()
        self.mode_btn.setEnabled(True)
        self.mode_btn.setChecked(True)  # switch to review
        self._show_clip_frame(0)

    def _on_mode_toggle(self, review_on: bool) -> None:
        self._review_mode = review_on
        self.video.set_original(None)
        if review_on and self._clip_path:
            self.video.set_reference(self._clip_reference(self._clip_path))   # this jump's own/ROI reference
            self._update_clip_ref_state()
        self.bottom.show_review(review_on)
        self._show_overlay_menu(review_on)
        self.mode_btn.setText("Back to Live" if review_on else "Go to Review")
        self._refresh_verdict_panel()
        if review_on and self._clip_frames:
            self._show_clip_frame(self._clip_index)
        elif not review_on:
            self._stop_playback()
            self.video.set_compare(None)
            self._back_to_live_reference()
            self.video.reset_view()                      # live always starts on the full picture
        if review_on:
            self.roi_edit_btn.setChecked(False)
            self.video.set_roi(None)
            self._update_rotation_hint()

    # ---- frame interpolation (virtual timeline; originals unchanged) ------------
    def _setup_interp(self) -> None:
        from ..video.interp import Interpolator, Timeline

        if self._interp is not None:
            self._interp.close()
            self._interp = None
        if not self._clip_frames:
            return
        factor = self.review.factor()
        orig = self._timeline.split(self._virt)[0] if self._timeline else self._clip_index
        self._timeline = Timeline(len(self._clip_frames), self._clip_fps, factor)
        if factor > 1:
            fi = self.settings.interp()
            self._interp = Interpolator(self._clip_frames, self._timeline, method=self.review.method(),
                                        gpu=fi["accel"], cache_mb=fi["cache_mb"], radius=fi["radius"],
                                        on_ready=self._interp_ready.emit, on_notice=self._interp_notice.emit)
            if self._interp.method != self.review.method():
                self.review.set_method(self._interp.method)
        self.review.set_total_frames(self._timeline.count)
        self._virt = self._timeline.from_original(orig)
        self.review.prepare_btn.setVisible(False)
        self.review.progress.setVisible(False)
        self._fragment = None

    def _on_interp_factor(self, factor: int) -> None:
        if factor > 1:
            self._interp_last = factor
        self._stop_playback()
        self._setup_interp()
        if self._review_mode:
            self._show_virtual(self._virt)

    def _on_interp_settings(self) -> None:
        fi = self.settings.interp()
        self.config.set("interpolation", fi)
        self.config.save()
        if self._interp is not None:            # live: cache size, radius, acceleration
            self._interp.cache_bytes = int(fi["cache_mb"]) * 1024 * 1024
            self._interp.radius = int(fi["radius"])
            self._interp.gpu = fi["accel"]
        self._apply_interp_enabled()
        if self._review_mode and self._clip_frames:
            self._show_virtual(self._virt)      # info bar on/off right away

    def _apply_interp_enabled(self) -> None:
        on = bool(self.settings.interp()["enabled"])
        self.review.interp_combo.setEnabled(on)
        self.review.method_combo.setEnabled(on)
        if not on and self.review.factor() != 1:
            self.review.set_factor(1)

    def _clear_interp_cache(self) -> None:
        if self._interp is not None:
            self._interp.clear()
        self._set_status("Cache met tussenbeelden gewist.")

    def _toggle_interp(self) -> None:
        if not self._review_mode or not self.settings.interp()["enabled"]:
            return
        self.review.set_factor(1 if self.review.factor() > 1 else self._interp_last)

    def _go_nearest_original(self) -> bool:
        if not (self._review_mode and self._timeline and not self._timeline.is_original(self._virt)):
            return False
        self._stop_playback()
        self._show_clip_frame(self._timeline.nearest_original(self._virt))
        return True

    def _on_overlay_key(self) -> None:
        if not self._go_nearest_original() and self.ov_toggle.isEnabled():
            self.ov_toggle.toggle()

    def _on_interp_ready(self, v: int) -> None:
        if v == self._virt and self._review_mode:
            self._show_virtual(v, request=False)
        if getattr(self, "_fragment", None) and self._interp is not None:
            left = len(self._interp.missing(*self._fragment))
            self.review.progress.setValue(self.review.progress.maximum() - left)
            if left == 0:
                self._fragment = None
                self.review.progress.setVisible(False)
                self._set_status("Fragment voorbereid.")

    def _prepare_fragment(self) -> None:
        if self._interp is None:
            return
        frames = max(1, round(self.settings.interp()["fragment_s"] * self._clip_fps))
        r = frames * self._timeline.factor
        self._fragment = (self._virt - r, self._virt + r)
        self._interp.request(self._virt, radius_frames=frames)
        total = len(self._interp.missing(*self._fragment))
        self.review.progress.setRange(0, max(1, total))
        self.review.progress.setValue(0)
        self.review.progress.setVisible(total > 0)
        self.review.prepare_btn.setVisible(False)
        if not total:
            self._fragment = None

    def current_frame_info(self) -> dict:
        from ..video.interp import frame_info

        return frame_info(self._timeline, self._virt) if self._timeline else {}

    def _show_virtual(self, v: int, request: bool = True) -> None:
        if not self._clip_frames or self._timeline is None:
            return
        tl = self._timeline
        v = max(0, min(int(v), tl.count - 1))
        self._virt = v
        i, sub = tl.split(v)
        self._clip_index = i
        img = self._clip_frames[i] if sub == 0 else (self._interp.get(v) if self._interp else None)
        waiting = img is None
        if waiting:
            img = self._clip_frames[i]
        self.video.set_frame(img)
        if self.video.view_mode() not in ("corr_ov", "corr"):
            self._update_original_view()
        self.review.set_current_frame(v)
        if tl.factor > 1 and self.settings.interp()["show_info"]:
            lines = [f"{tl.fps:g} fps \u2192 {tl.virtual_fps:g} fps", f"origineel #{i + 1}",
                     f"virtueel #{v + 1}/{tl.count}", f"{tl.time_ms(v):.3f} ms"]
            if waiting:
                lines.append("berekenen\u2026")
            self.video.set_frame_info(lines, estimated=sub != 0)
        else:
            self.video.set_frame_info(None)
        self._update_compare()
        if request and self._interp is not None and not getattr(self, "_fragment", None):
            self._interp.request(v)             # (a fragment being prepared keeps its queue)
            # cannot keep up (playback or long jumps): offer to prepare the take-off fragment
            self.review.prepare_btn.setVisible(self._interp.pending() > 4 * tl.factor
                                               and not getattr(self, "_fragment", None))

    def _update_compare(self) -> None:
        """Original next to / under the in-between frame (only while on an in-between frame)."""
        mode, tl = self.review.compare_mode(), self._timeline
        if not (mode and self._review_mode and tl and tl.factor > 1 and not tl.is_original(self._virt)):
            self.video.set_compare(None)
            return
        if self._interp is None or self._interp.get(self._virt) is None:
            self.video.set_compare(None)        # in-between not ready yet (shows a placeholder)
            return
        o = tl.nearest_original(self._virt)
        self.video.set_compare(mode, self._clip_frames[o], self.review.compare_split_value(),
                               f"ORIGINEEL #{o + 1}")

    def _export_slowmo(self) -> None:
        from .slowmo_dialog import SlowmoDialog

        if not self._clip_frames:
            return
        self._stop_playback()
        from ..core.results import attempt_number, export_caption

        row = self.results.get(self._current_jump_id) if self._current_jump_id is not None else None
        rows = context_rows(self.results.jumps(), self._competition_context())
        caption = export_caption(row, attempt_number(rows, self._current_jump_id) if row else 0)
        dlg = SlowmoDialog(self, self._clip_frames, self._clip_fps, self._clip_path, self._clip_index,
                           self.review.factor(), self.review.method(), self.settings.interp(), caption)
        if dlg.exec() and dlg.written:
            self._set_status(f"Slow-motion opgeslagen: {dlg.written}")
        dlg.deleteLater()                       # frees its reference to the clip frames

    def _show_clip_frame(self, idx: int) -> None:
        """Show ORIGINAL frame idx (all callers outside the player use original numbers)."""
        if not self._clip_frames:
            return
        if self._timeline is None:
            self._setup_interp()
        self._show_virtual(self._timeline.from_original(idx))

    def _step_clip(self, delta: int) -> None:
        if not self._review_mode or not self._clip_frames:
            return
        self._stop_playback()
        self._show_virtual(self._virt + delta)

    def _on_scroll_step(self, delta: int) -> None:
        # Mouse wheel without modifiers: frame-by-frame, review only.
        if self._review_mode and self._clip_frames:
            self._step_clip(delta)

    def _seek_clip(self, v: int) -> None:
        if self._clip_frames:
            self._show_virtual(v)

    def _on_play_toggled(self, playing: bool) -> None:
        if playing and self._clip_frames:
            self._start_playback()
        else:
            self._stop_playback()

    def _start_playback(self) -> None:
        speed = max(0.1, self.review.speed_value())
        vfps = self._timeline.virtual_fps if self._timeline else self._clip_fps
        self._play_rate = vfps * speed                  # virtual frames per second of wall time
        self._play_origin = (time.monotonic(), self._virt)
        self._play_timer.start(max(10, int(1000.0 / self._play_rate)))

    def _stop_playback(self) -> None:
        self._play_timer.stop()
        self.review.set_playing(False)

    def _on_speed_changed(self, _speed: float) -> None:
        self.config.set("review_speed", _speed)
        if self._play_timer.isActive():
            self._start_playback()

    def _advance_clip(self) -> None:
        if not self._clip_frames:
            self._stop_playback()
            return
        if self._timeline is None or self._virt >= self._timeline.count - 1:
            self._stop_playback()
            return
        # from elapsed time, so high virtual rates (e.g. 960 fps) keep the chosen speed
        t0, v0 = getattr(self, "_play_origin", (time.monotonic(), self._virt))
        target = v0 + int((time.monotonic() - t0) * getattr(self, "_play_rate", self._clip_fps))
        if target > self._virt:
            self._show_virtual(min(self._timeline.count - 1, target))

    # ============================================================= reference
    def _build_reference_popup(self) -> None:
        self.ref_popup = QDialog(self, Qt.Popup)
        self.ref_popup.setObjectName("Panel")
        lay = QVBoxLayout(self.ref_popup)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        title = QLabel("REFERENCE  (nullijn + 20 cm)")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)
        self.set_ref_btn = QPushButton("Set / Recall")
        self.set_ref_btn.setToolTip("De 4 referentiepunten opnieuw zetten, bv. als de camera bewogen is.")
        self.set_ref_btn.setToolTip("Kalibratie: 5 punten op de nullijn en 5 op de referentielijn (lenscorrectie "
                                    "+ referentie), bv. als de camera bewogen is.")
        self.set_ref_btn.clicked.connect(lambda: self._reference_action(
            "Opnieuw kalibreren?",
            "Je zet 5 punten op de nullijn en 5 op de referentielijn in het originele camerabeeld. "
            "De huidige kalibratie blijft gelden tot je de nieuwe toepast.",
            self._start_calibration))
        self.clear_ref_btn = QPushButton("Clear")
        self.clear_ref_btn.setToolTip("De referentie (nullijn en 20 cm) wissen.")
        self.clear_ref_btn.clicked.connect(lambda: self._reference_action(
            "Referentie wissen?", "De nullijn en de 20 cm-schaal worden verwijderd.", self._clear_reference))
        lay.addWidget(self.set_ref_btn)
        lay.addWidget(self.clear_ref_btn)

    def _open_reference_popup(self) -> None:
        self.ref_popup.adjustSize()
        self.ref_popup.move(self.ref_btn.mapToGlobal(QPoint(0, -self.ref_popup.sizeHint().height() - 4)))
        self.ref_popup.show()

    def _reference_action(self, title: str, text: str, action) -> None:
        self.ref_popup.hide()
        if self._confirm(title, text + "\n\nWeet je het zeker?"):
            action()

    def _confirm_on_estimated(self) -> str:
        """'yes' | 'original' | 'no' for a decision while an in-between frame is shown."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle("Beslissing op een tussenbeeld")
        box.setText("Je staat op een TUSSENBEELD (geschat), niet op een origineel beeld.")
        box.setInformativeText("Een officiële beslissing hoort op een origineel beeld. Toch beslissen?")
        yes = box.addButton("Toch beslissen", QMessageBox.YesRole)
        orig = box.addButton("Naar origineel beeld", QMessageBox.AcceptRole)
        no = box.addButton("Annuleren", QMessageBox.RejectRole)
        box.setDefaultButton(orig)
        box.setEscapeButton(no)
        box.exec()
        return {id(yes): "yes", id(orig): "original"}.get(id(box.clickedButton()), "no")

    def _confirm(self, title: str, text: str) -> bool:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle(title)
        box.setText(title)
        box.setInformativeText(text)
        yes = box.addButton("Ja", QMessageBox.YesRole)
        no = box.addButton("Nee", QMessageBox.NoRole)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.exec()
        return box.clickedButton() is yes

    def _begin_set_reference(self) -> None:
        self.measure_btn.setChecked(False)
        self.video.begin_set_reference()

    def _clear_reference(self) -> None:
        ref = self.video.reference()
        ref.clear()
        self.video.set_reference(ref)
        self._persist_reference()
        self.readout.setText("— cm")
        self._set_prop(self.readout, "state", "")
        self._last_measure = (None, False)
        self.video.clear_measurement()
        self._set_status("Reference cleared.")

    def _update_record_enabled(self) -> None:
        pass  # recording allowed regardless of reference; kept for future rules

    # =============================================================== measure
    def _on_measure_toggle(self, on: bool) -> None:
        self.video.set_mode(MODE_MEASURE if on else MODE_IDLE)
        if not on:
            self.video.clear_measurement()

    def _auto_verdict_on(self) -> bool:
        return bool(self.analysis.values().get("auto_verdict", True))

    def _apply_foul_alert(self) -> None:
        """Red OVERTREDING only when foul alerts AND the automatic indication are on."""
        self.video.set_foul_alert(self.foul_check.isChecked() and self._auto_verdict_on())
        self._style_readout()

    def _on_measured(self, cm: float, foul: bool = False) -> None:
        self._last_measure = (cm, foul)
        self._style_readout()
        if self._review_mode and self._current_jump_id is not None:
            info = self.current_frame_info()
            between = info.get("between") if info and not info.get("is_original", True) else None
            self.results.set_measurement(self._current_jump_id, cm, foul,
                                         frame_index=info.get("original", self._clip_index), between=between,
                                         auto=self._auto_verdict_on())
            self._refresh_verdict_panel()

    # ============================================================ shortcuts
    def _install_shortcuts(self) -> None:
        actions = {
            "play_pause": lambda: self._review_mode and self.review.play_btn.toggle(),
            "step_back": lambda: self._roi_arrow(True, -1) or self._step_clip(-1),
            "step_fwd": lambda: self._roi_arrow(True, 1) or self._step_clip(1),
            "step_back10": lambda: self._roi_arrow(True, -10) or self._step_clip(-10),
            "step_fwd10": lambda: self._roi_arrow(True, 10) or self._step_clip(10),
            "first_frame": lambda: self._review_mode and self._seek_clip(0),
            "last_frame": lambda: self._review_mode and self._timeline and self._seek_clip(self._timeline.count - 1),
            "interp_toggle": self._toggle_interp,
            "speed_up": lambda: self._roi_arrow(False, -1) or (self._review_mode and not self._in_combo()
                                                                  and self.review.nudge_speed(0.1)),
            "speed_down": lambda: self._roi_arrow(False, 1) or (self._review_mode and not self._in_combo()
                                                                 and self.review.nudge_speed(-0.1)),
            "record": lambda: not self._review_mode and self.record_btn.isEnabled() and self.record_btn.click(),
            "toggle_review": lambda: self.mode_btn.isEnabled() and self.mode_btn.toggle(),
            "measure": lambda: self.measure_btn.isEnabled() and self.measure_btn.toggle(),
            "auto_measure": self.auto_btn.click,
            "empty_frame": self.empty_btn.click,
            "remove_measurement": self._remove_measurement,
            "valid": lambda: self.verdict_panel.isVisible() and self.valid_btn.click(),
            "foul": lambda: self.verdict_panel.isVisible() and self.foul_btn.click(),
            "next_athlete": self._next_athlete,
            "photo_view": self.photo_view_btn.click,
            "photo_full": self.photo_full_btn.click,
            "reset_zoom": self.video.reset_view,
            "overlay": self._on_overlay_key,
            "nudge_left": lambda: self._nudge_measure(-1, 0),
            "nudge_right": lambda: self._nudge_measure(1, 0),
            "nudge_up": lambda: self._nudge_measure(0, -1),
            "nudge_down": lambda: self._nudge_measure(0, 1),
            "roi_up10": lambda: self.video.nudge_roi(False, -10),
            "roi_down10": lambda: self.video.nudge_roi(False, 10),
        }
        for sc in getattr(self, "_shortcuts", {}).values():     # operator changed a key: rebuild
            sc.setEnabled(False)
            sc.deleteLater()
        self._shortcuts = {}
        for action, key in shortcuts.effective(self.config.get("shortcuts")).items():
            if key:
                sc = QShortcut(QKeySequence(key), self)
                sc.activated.connect(actions[action])
                self._shortcuts[key] = sc

    def _nudge_measure(self, dx: int, dy: int) -> None:
        """Move the measuring point one source pixel (not while typing in a text field)."""
        if isinstance(QApplication.focusWidget(), QLineEdit):
            return
        if self.video.calibrating():
            self.calib_panel.nudge(dx, dy)
            return
        if not self._review_mode and self.video.nudge_reference(dx, dy):   # live: selected reference point
            return
        self.video.nudge_measure(dx, dy)

    @staticmethod
    def _in_combo() -> bool:
        """Up/Down belong to a focused dropdown (e.g. the athlete list)."""
        w = QApplication.focusWidget()
        return isinstance(w, QComboBox) or isinstance(getattr(w, "parent", lambda: None)(), QComboBox)

    def _remove_measurement(self) -> None:
        # Esc while typing (e.g. athlete name) belongs to the text field.
        if not self.video.has_measurement() or isinstance(QApplication.focusWidget(), QLineEdit):
            return
        self.video.clear_measurement()
        self._last_measure = (None, False)
        self.readout.setText("— cm")
        self._set_prop(self.readout, "state", "")
        if self._review_mode and self._current_jump_id is not None:
            self.results.clear_measurement(self._current_jump_id)
            self._refresh_verdict_panel()
        self._set_status("Meting verwijderd.")

    def _style_readout(self) -> None:
        cm, foul = getattr(self, "_last_measure", (None, False))
        if cm is None:
            return
        value = f"\u2212{cm:.1f} cm" if foul else f"{cm:.1f} cm"    # other side of the null line = negative
        if foul and self.foul_check.isChecked() and self._auto_verdict_on():
            self.readout.setText(f"OVERTREDING  {value}")
            self._set_prop(self.readout, "state", "foul")
        else:
            self.readout.setText(value)
            self._set_prop(self.readout, "state", "")
        if self._review_mode and self._timeline and not self._timeline.is_original(self._virt):
            self.readout.setText(self.readout.text() + "  (geschat)")
            self._set_prop(self.readout, "state", "estimated")

    def _on_foul_toggle(self, on: bool) -> None:
        self.config.set("foul_alert", bool(on))
        self.config.save()
        self._apply_foul_alert()

    # =============================================================== overlay
    def _selected_side(self) -> Optional[str]:
        return "behind" if self.ov_behind.isChecked() else "front"

    def _on_overlay_toggled(self, on: bool) -> None:
        self.ov_toggle.setText("OVERLAY  AAN" if on else "OVERLAY  UIT")
        for w in (self.ov_front, self.ov_behind):
            w.setEnabled(on)
        self._apply_overlay()

    def _apply_overlay(self, *_args) -> None:
        side = self._selected_side()
        on = self.ov_toggle.isChecked()
        alpha = self.alpha_slider.value() / 100.0
        self.video.set_overlay(side if on else None, self._overlay_color_bgr, alpha)
        self.config.update("overlay", side=side, enabled=on,
                           color_bgr=list(self._overlay_color_bgr), alpha=alpha)
        self.config.save()

    def _pick_overlay_color(self) -> None:
        b, g, r = self._overlay_color_bgr
        chosen = QColorDialog.getColor(QColor(r, g, b), self, "Overlay colour")
        if chosen.isValid():
            self._overlay_color_bgr = [chosen.blue(), chosen.green(), chosen.red()]
            self._update_color_swatch()
            self._apply_overlay()

    def _update_color_swatch(self) -> None:
        b, g, r = self._overlay_color_bgr
        self.color_btn.setStyleSheet(
            f"background-color: rgb({r},{g},{b}); color:#fff; border:1px solid #2b2f38;"
            "border-radius:8px; padding:8px 14px; font-weight:600;")

    def _flip_overlay_side(self) -> None:
        ref = self.video.reference()
        ref.flip_front()
        self.video.set_reference(ref)
        self._persist_reference()
        self._apply_overlay()

    # ================================================================ camera
    def _on_camera_connect(self, host: str, port: int, protocol: str) -> None:
        if not host:
            self._set_status("Enter the camera IP address first.")
            return
        from ..hardware.zowiecam import ZowieCamController

        self.camera = ZowieCamController(
            host, port=port, protocol=protocol,
            http_base=self.config.get("camera", {}).get("http_base") or None,
        )
        self.config.update("camera", host=host, port=port, protocol=protocol)
        self.config.save()
        self._set_status(f"Verbinden met camera {host} ({protocol})\u2026")
        self._start_cam_monitor(self.camera.ping)

    def _start_cam_monitor(self, ping) -> None:
        """Background check about every 2 s; the Connect button shows grey / green / red."""
        from .cam_status import CamMonitor

        self._stop_cam_monitor()
        self.camera_bar.set_link_state(self._cam_link.connecting())
        self._cam_monitor = CamMonitor(ping, parent=self)
        self._cam_monitor.answered.connect(self._on_cam_answer)
        self._cam_monitor.start()

    def _stop_cam_monitor(self) -> None:
        mon = getattr(self, "_cam_monitor", None)
        if mon is not None:
            mon.answered.disconnect(self._on_cam_answer)
            mon.stop()
            self._cam_monitor = None

    def _on_cam_answer(self, ok: bool) -> None:
        before = self._cam_link.state
        state = self._cam_link.result(ok)
        self.camera_bar.set_link_state(state)
        if state == "lost" and before != "lost":
            self._set_status("Camerabediening weggevallen: de camera antwoordt niet meer. VTO blijft het proberen.")
        elif state == "ok" and before != "ok":
            self._set_status("Camera verbonden: de camera antwoordt." if before == "wait" else
                             "Camera antwoordt weer: de camerabediening werkt.")

    def _cam_call(self, method: str, value: int) -> None:
        if self.camera is None:
            self.camera_bar.set_expanded(True)
            self._set_status("Verbind eerst de camera via Cam Control.")
            return
        try:
            getattr(self.camera, method)(value)
        except Exception as exc:  # noqa: BLE001
            self._set_status(f"Camera command failed: {exc}")

    def _discover_cameras(self) -> None:
        if self._cam_scan is not None and self._cam_scan.isRunning():
            return
        from ..system.network import adapter_ipv4

        ip, bcast = adapter_ipv4(self.settings.selected_adapter())
        self.camera_bar.set_searching(True)
        self._set_status(f"Zoeken naar camera's {'via ' + ip if ip else 'op alle netwerken'}…")
        self._cam_scan = _CamScanThread(ip, bcast, self)
        self._cam_scan.found.connect(self._on_cameras_found)
        self._cam_scan.start()

    def _on_cameras_found(self, cameras: list) -> None:
        self.camera_bar.set_searching(False)
        if not cameras:
            extra = " en of Windows Firewall VTO toelaat" if sys.platform.startswith("win") else ""
            self._set_status(f"Geen camera's gevonden. Controleer netwerkkaart/kabel{extra}, of vul het adres handmatig in.")
            return
        self._set_status(f"{len(cameras)} camera('s) gevonden — kies er een.")
        self.camera_bar.show_discovered(cameras)

    # =============================================================== updates
    def _check_updates(self, manual: bool = False) -> None:
        if self._update_thread is not None and self._update_thread.isRunning():
            # A check is already running (e.g. the start-up one): show its result.
            self._update_manual = self._update_manual or manual
            return
        self._update_manual = manual
        if manual:
            self._set_status("Controleren op updates…")
        self._update_thread = _UpdateCheckThread(self)
        self._update_thread.done.connect(self._on_update_checked)
        self._update_thread.start()

    def _on_update_checked(self, release, message: str) -> None:
        manual = self._update_manual
        if release is None:
            if manual:
                QMessageBox.information(self, "Updates", message or f"U gebruikt de nieuwste versie (v{get_version()}).")
            return
        skip = (self.config.get("updates", {}) or {}).get("skip_version", "")
        if not manual and skip == release["version"]:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Nieuwe versie van VTO")
        box.setText(f"VTO {release['version']} is beschikbaar.\nU gebruikt nu v{get_version()}.")
        notes = (release.get("notes") or "").strip()
        if notes:
            box.setInformativeText("Wat is er nieuw:\n" + (notes[:600] + "…" if len(notes) > 600 else notes))
        download = box.addButton("Downloaden", QMessageBox.AcceptRole)
        box.addButton("Later", QMessageBox.RejectRole)
        skip_btn = box.addButton("Deze versie overslaan", QMessageBox.DestructiveRole)
        box.exec()
        if box.clickedButton() is download:
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices

            QDesktopServices.openUrl(QUrl(release["download_url"]))
        elif box.clickedButton() is skip_btn:
            self.config.update("updates", skip_version=release["version"])
            self.config.save()

    def _show_about(self) -> None:
        from ..version import get_build_date, get_commit, get_repo

        QMessageBox.about(self, "Over VTO",
                          f"VTO — Video Take-Off\nVersie {get_version()}\n"
                          f"Build: {get_build_date() or 'ontwikkelversie'}\n"
                          f"Commit: {get_commit() or '—'}\nBron: {get_repo() or '—'}")

    # ============================================================== athletes
    def _show_dialog(self, dlg) -> None:
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _on_link_toggled(self, on: bool) -> None:
        self.config.update("atletieknu", enabled=bool(on))
        self.config.save()
        self._apply_athlete_mode()

    def _on_athletes_loaded(self, section: dict) -> None:
        self._auto_stepped = False                  # new start list / group: first press steps normally
        self.config.set("atletieknu", section)
        self.config.save()
        self._apply_athlete_mode()
        self._set_status(f"{len(section.get('athletes') or [])} atleten geladen van Atletiek.nu.")

    def _refresh_startlist(self) -> None:
        from .competition_dialog import _Worker
        from .startlist_refresh import fetch_args

        section = self.config.get("atletieknu", {}) or {}
        job = fetch_args(section)
        if job is None:
            self._set_status("Geen startlijst van Atletiek.nu geladen om te vernieuwen.")
            return
        self.refresh_list_btn.setEnabled(False)
        self._set_status("Startlijst vernieuwen…")
        self._refresh_worker = _Worker(job[0], *job[1], parent=self)
        self._refresh_worker.done.connect(self._on_startlist_refreshed)
        self._refresh_worker.start()

    def _on_startlist_refreshed(self, athletes, error: str) -> None:
        from .startlist_refresh import StartlistDiffDialog, diff_athletes

        self.refresh_list_btn.setEnabled(True)
        if error:
            self._set_status(f"Startlijst vernieuwen mislukt: {error}")
            return
        old = (self.config.get("atletieknu", {}) or {}).get("athletes") or []
        d = diff_athletes(old, athletes or [])
        dlg = StartlistDiffDialog(d, athletes or [], self)
        dlg.apply_requested.connect(self._apply_refreshed_list)
        self._startlist_dialog = dlg
        self._show_dialog(dlg)
        self._set_status(f"Startlijst: {len(d['added'])} nieuw, {len(d['removed'])} afgemeld, "
                         f"{len(d['changed'])} gewijzigd.")

    def _apply_refreshed_list(self, athletes: list) -> None:
        from .startlist_refresh import apply_refresh

        section = apply_refresh(self.config.get("atletieknu", {}) or {}, athletes)
        self.config.set("atletieknu", section)
        self.config.save()
        self._apply_athlete_mode()
        self._set_status(f"Startlijst bijgewerkt: {len(athletes)} atleten.")

    def _apply_athlete_mode(self) -> None:
        cfg = self.config.get("atletieknu", {}) or {}
        combo = self.athlete_combo
        combo.blockSignals(True)
        combo.clear()
        athletes = cfg.get("athletes") or []
        self.round_label.setText("")
        if cfg.get("enabled") and athletes:
            for i, a in enumerate(athletes, 1):
                combo.addItem(f"{i}. {self._athlete_key(a)}", a)
            index, round_no = self._cursor()
            combo.setCurrentIndex(index if index < len(athletes) else 0)
            self.round_label.setText(f"RONDE {round_no}")
            combo.lineEdit().setPlaceholderText(
                f"Kies atleet · {(cfg.get('event') or {}).get('time', '')} "
                f"{(cfg.get('discipline') or {}).get('name', '')} {(cfg.get('group') or {}).get('name', '')}")
        else:
            combo.lineEdit().setPlaceholderText(
                "Laad eerst atleten via Wedstrijd" if cfg.get("enabled") else "Naam of borstnummer")
            combo.setEditText(self.config.get("athlete_text", ""))
        combo.blockSignals(False)
        self._refresh_hss_combo()
        self._refresh_live()

    # ---- start-list order ------------------------------------------------------
    @staticmethod
    def _athlete_key(a: dict) -> str:
        return athlete_label({"athlete": a.get("name", ""), "bib": a.get("bib", "")})

    def _start_list(self) -> list:
        cfg = self.config.get("atletieknu", {}) or {}
        return list(cfg.get("athletes") or []) if cfg.get("enabled") else []

    def _cursor(self):
        cur = (self.config.get("atletieknu", {}) or {}).get("cursor") or {}
        return int(cur.get("index", 0)), int(cur.get("round", 1))

    def _set_cursor(self, index: int, round_no: int) -> None:
        self.config.update("atletieknu", cursor={"index": index, "round": round_no})
        self.config.save()

    def _on_athlete_picked(self, index: int) -> None:
        self._auto_stepped = False                             # operator chose by hand
        if self._start_list() and index >= 0:
            self._set_cursor(index, self._cursor()[1])
            self._refresh_live()

    def _next_athlete(self) -> None:
        """Manual 'Volgende atleet': always one step on the start list, back to the live image."""
        if self._review_mode:
            self.mode_btn.setChecked(False)
        athletes = self._start_list()
        if not athletes:
            self._set_status("Geen startlijst geladen (Wedstrijd \u2192 Atletiek.nu).")
            return
        if self._auto_stepped:
            # The verdict (e.g. overruling VTO's foul) already selected the next athlete: don't skip one.
            self._auto_stepped = False
            index, round_no = self._cursor()
            self._set_status(f"Volgende atleet: {self._athlete_key(athletes[index])}  (ronde {round_no})")
            return
        if self._current_jump_id is not None:
            self._advanced_jumps.add(self._current_jump_id)  # a later verdict must not skip again
        index, round_no = next_in_order(*self._cursor(), len(athletes))
        self._set_cursor(index, round_no)
        self._apply_athlete_mode()
        self._set_status(f"Volgende atleet: {self._athlete_key(athletes[index])}  (ronde {round_no})")

    def _maybe_advance(self, jump_id: int) -> None:
        """After Geldig/Overtreding on the jump just recorded for the current athlete."""
        athletes = self._start_list()
        if not athletes or jump_id != self._last_recorded_id or jump_id in self._advanced_jumps:
            return
        index, round_no = self._cursor()
        row = self.results.get(jump_id) or {}
        if index >= len(athletes) or athlete_label(row) != self._athlete_key(athletes[index]):
            return
        self._advanced_jumps.add(jump_id)
        self._auto_stepped = True                              # 'Volgende atleet' now only goes live
        index, round_no = next_in_order(index, round_no, len(athletes))
        self._set_cursor(index, round_no)
        self._apply_athlete_mode()
        self._set_status(f"Volgende atleet: {self._athlete_key(athletes[index])}  (ronde {round_no})")

    # ---- live results panel ------------------------------------------------------
    def _on_live_toggled(self, on: bool) -> None:
        self.live_panel.setVisible(on)
        self.config.set("live_panel", bool(on))
        self.config.save()
        self._refresh_live()

    def _open_up_next(self) -> None:
        self._refresh_up_next()
        self.up_next.show_on_best_screen()

    def _up_next_state(self):
        """(now, next, event text, next title) for the large display."""
        athletes = self._start_list()
        context = self._competition_context()
        event = " · ".join(v for v in (context.get("discipline", ""), context.get("group", "")) if v)
        if not athletes:
            return self._current_athlete(), None, event, "VOLGENDE"
        index, round_no = self._cursor()
        index = index if index < len(athletes) else 0
        nxt, nxt_round = next_in_order(index, round_no, len(athletes))
        title = "VOLGENDE" if nxt_round == round_no else f"VOLGENDE  ·  RONDE {nxt_round}"
        event = f"{event}  ·  RONDE {round_no}" if event else f"RONDE {round_no}"
        return athletes[index], (athletes[nxt] if len(athletes) > 1 else None), event, title

    def _best_valid(self) -> dict:
        """athlete label -> best valid take-off (cm) in the running event."""
        rows = context_rows(self.results.jumps(), self._competition_context())
        return {s["athlete"]: s["best_valid_cm"] for s in live_summary(rows, [])}

    def _refresh_up_next(self) -> None:
        if self.up_next.isVisible():
            now, nxt, event, title = self._up_next_state()
            best = self._best_valid()

            def key(a):
                return athlete_label({"athlete": (a or {}).get("name", ""), "bib": (a or {}).get("bib", "")})

            self.up_next.set_state(now, nxt, event, title, best.get(key(now)), best.get(key(nxt)))

    def _refresh_live(self) -> None:
        self._refresh_up_next()
        if not self.live_panel.isVisibleTo(self):
            return
        context = self._competition_context()
        rows = context_rows(self.results.jumps(), context)
        athletes = self._start_list()
        order = [self._athlete_key(a) for a in athletes]
        index, round_no = self._cursor()
        current = order[index] if athletes and index < len(order) else athlete_label(
            {"athlete": self._current_athlete().get("name", ""), "bib": self._current_athlete().get("bib", "")})
        if any(context.values()):
            text = " · ".join(v for v in (context["discipline"], context["group"]) if v)
            text += f"  —  ronde {round_no}" if athletes else ""
        else:
            text = "Sprongen van vandaag (zonder Atletiek.nu)"
        self.live_panel.set_rows(live_summary(rows, order), current, text)

    def _current_athlete(self) -> dict:
        import re

        text = self.athlete_combo.currentText().strip()
        i = self.athlete_combo.findText(text)
        if i >= 0 and self.athlete_combo.itemData(i):
            return dict(self.athlete_combo.itemData(i))
        if text.isdigit():
            return {"name": "", "bib": text}
        m = re.match(r"^(\d+)\s*[-–]?\s+(.+)$", text)
        if m:
            return {"bib": m.group(1), "name": m.group(2)}
        return {"name": text}

    def _competition_context(self) -> dict:
        cfg = self.config.get("atletieknu", {}) or {}
        if not cfg.get("enabled"):
            return {}
        start = (cfg.get("event") or {}).get("time", "")
        group = (cfg.get("group") or {}).get("name", "")
        return {"competition": (cfg.get("competition") or {}).get("name", ""),
                "discipline": (cfg.get("discipline") or {}).get("name", ""),
                "group": f"{start} {group}".strip() if start else group}

    # ============================================================== verdict
    def _build_verdict_panel(self) -> QFrame:
        self.verdict_panel = QFrame()
        self.verdict_panel.setObjectName("Panel")
        lay = QHBoxLayout(self.verdict_panel)
        lay.setContentsMargins(14, 8, 14, 8)
        lay.setSpacing(12)
        title = QLabel("UITSLAG")
        title.setObjectName("SectionTitle")
        lay.addWidget(title)
        self.verdict_info = QLabel("—")
        self.verdict_info.setObjectName("Readout")
        lay.addWidget(self.verdict_info, 1)
        self.verdict_auto = QLabel("")
        self.verdict_auto.setObjectName("Hint")
        lay.addWidget(self.verdict_auto)
        self.valid_btn = QPushButton("Geldig")
        self.foul_btn = QPushButton("Overtreding")
        group = QButtonGroup(self)
        for b in (self.valid_btn, self.foul_btn):
            b.setCheckable(True)
            group.addButton(b)
            lay.addWidget(b)
        self.valid_btn.setStyleSheet("QPushButton:checked{background:#1f8a5b;color:#fff;}")
        self.foul_btn.setStyleSheet("QPushButton:checked{background:#c62828;color:#fff;}")
        self.valid_btn.clicked.connect(lambda: self._set_verdict(VALID))
        self.foul_btn.clicked.connect(lambda: self._set_verdict(FOUL))
        self.reason_combo = QComboBox()
        self.reason_combo.addItems(REASONS)
        self.reason_combo.setToolTip("Reden van de overtreding (bv. landing of uitstappen).")
        self.reason_combo.activated.connect(lambda _i: self._set_verdict(FOUL) if self.foul_btn.isChecked() else None)
        lay.addWidget(self.reason_combo)
        self.next_athlete_btn = QPushButton("Volgende atleet \u25b6")
        self.next_athlete_btn.setToolTip("Naar de volgende atleet op de startlijst (N).")
        self.next_athlete_btn.clicked.connect(self._next_athlete)
        lay.addWidget(self.next_athlete_btn)
        self.verdict_panel.setVisible(False)
        return self.verdict_panel

    def _set_verdict(self, verdict: str) -> None:
        if self._current_jump_id is None:
            return
        if self._review_mode and self._timeline and not self._timeline.is_original(self._virt):
            choice = self._confirm_on_estimated()
            if choice != "yes":
                if choice == "original":
                    self._go_nearest_original()
                self._refresh_verdict_panel()        # buttons back to the stored verdict
                return
        reason = self.reason_combo.currentText() if verdict == FOUL else ""
        row = self.results.set_verdict(self._current_jump_id, verdict, reason)
        if self.up_next.isVisible() and row:
            self.up_next.show_result(athlete_label(row), verdict == VALID, row.get("distance_cm"))
        self._refresh_verdict_panel()
        self._maybe_advance(self._current_jump_id)

    def _refresh_verdict_panel(self) -> None:
        self._refresh_live()
        row = self.results.get(self._current_jump_id) if self._current_jump_id is not None else None
        self.verdict_panel.setVisible(bool(self._review_mode and row))
        self.next_athlete_btn.setVisible(bool(self._start_list()))
        if not row:
            return
        from ..core.results import athlete_label

        dist = row.get("distance_cm")
        self.verdict_info.setText(
            f"{athlete_label(row)}   ·   " + ("nog niet gemeten" if dist is None else f"{dist:.1f} cm"))
        self.valid_btn.setChecked(row.get("verdict") == VALID)
        self.foul_btn.setChecked(row.get("verdict") == FOUL)
        if row.get("reason"):
            self.reason_combo.setCurrentText(row["reason"])
        self.reason_combo.setEnabled(row.get("verdict") == FOUL)
        auto = row.get("auto_verdict")
        self.verdict_auto.setText(
            "" if not auto else f"VTO: {auto}" + ("  ·  overruled" if row.get("overridden") else ""))

    def _open_clip_from_results(self, path: str) -> None:
        self._load_clip(path)
        self._refresh_verdict_panel()

    # ============================================================ clip scan
    def _scan_recorded_clip(self) -> None:
        ref = self.video.reference()
        if not ref.is_complete() or not self._clip_frames:
            return
        if self._scan_thread is not None and self._scan_thread.isRunning():
            return
        self._set_status("Afzetframe zoeken in de opname…")
        params = self.analysis.values()
        self._scan_thread = _ClipScanThread(self._clip_frames, Reference.from_dict(ref.to_dict()),
                                            int(params.get("threshold", 35)), self,
                                            shadow=bool(params.get("shadow_reduction", True)))
        self._scan_thread.done.connect(self._on_clip_scanned)
        self._scan_thread.start()

    def _on_clip_scanned(self, result, error: str) -> None:
        if error:
            self._set_status(f"Afzetframe zoeken mislukt: {error}")
            return
        if not result:
            self._set_status("Geen afzet gevonden in de opname — meet handmatig.")
            return
        idx, point = result
        self._stop_playback()
        self._show_clip_frame(idx)
        if not self.analysis.values().get("auto_verdict", True):
            self._set_status(f"Afzetframe {idx + 1}: de afzetvoet komt los. Meet en beslis met de hand.")
            return
        if self.analysis.values().get("method") == "ai":
            self._auto_measure()
            return
        self.video.set_measure_point(point, auto=True)
        self._set_status(f"Afzetframe {idx + 1} gekozen en gemeten (voorstel). Shift+klik om te verplaatsen.")

    def _preview_data(self):
        frame = self.video.current_frame()
        ref = self.video.reference()
        empty = self._empty_frame
        if empty is None and self._review_mode and self._clip_frames:
            empty = self._clip_frames[0]
        if frame is None or empty is None or not ref.is_complete() or empty.shape != frame.shape:
            return None
        return frame, empty, ref

    # ========================================================== auto measure
    def _open_analysis(self) -> None:
        self._open_settings_page(self.analysis)

    def _persist_analysis(self) -> None:
        self.config.set("auto_measure", self.analysis.values())
        self.config.save()

    def _hint(self, widget, msg: str) -> None:
        """Status line plus a balloon at the button, so feedback is always visible."""
        self._set_status(msg)
        QToolTip.showText(widget.mapToGlobal(QPoint(0, widget.height() + 2)), msg, widget, QRect(), 6000)

    def _update_empty_btn(self) -> None:
        has = self._empty_frame is not None
        self.empty_btn.setText("Leeg beeld \u2713" if has else "Leeg beeld")
        self._set_prop(self.empty_btn, "ok", bool(has))

    def _set_empty_frame(self) -> None:
        frame = self.video.current_frame()
        if frame is None:
            self._hint(self.empty_btn, "Geen beeld: start eerst een bron of open een opname.")
            return
        self._empty_frame = frame.copy()
        self._update_empty_btn()
        self._hint(self.empty_btn, "Leeg beeld ingesteld: dit frame wordt gebruikt om de schoen te vinden.")

    def _auto_measure(self) -> None:
        if self._auto_thread is not None and self._auto_thread.isRunning():
            return
        frame = self.video.current_frame()
        ref = self.video.reference()
        if frame is None:
            self._hint(self.auto_btn, "Geen beeld om te meten: start eerst een bron of open een opname.")
            return
        if not ref.is_complete():
            self._hint(self.auto_btn, "Zet eerst de volledige referentie (Reference \u2192 Set / Recall, 4 punten).")
            return
        params = self.analysis.values()
        method = params["method"]
        background = self._empty_frame
        if background is None and self._review_mode and self._clip_frames:
            background = self._clip_frames[0]
        if method == "diff" and background is None:
            self._hint(self.auto_btn, "Klik eerst op 'Leeg beeld' wanneer er niemand op de plank staat.")
            return
        if method == "diff" and background.shape != frame.shape:
            self._hint(self.auto_btn, "Het lege beeld heeft een ander formaat: klik opnieuw op 'Leeg beeld'.")
            return
        self.auto_btn.setEnabled(False)
        self.auto_btn.setText("Zoeken…")
        self._set_status("AI zoekt de schoen…" if method == "ai" else "Schoen zoeken…")
        self._auto_thread = _AutoMeasureThread(
            method, frame.copy(), background, Reference.from_dict(ref.to_dict()), params, self)
        self._auto_thread.done.connect(self._on_auto_measured)
        self._auto_thread.start()

    def _on_auto_measured(self, point, error: str) -> None:
        self.auto_btn.setEnabled(True)
        self.auto_btn.setText("Auto-meten")
        if error:
            self._hint(self.auto_btn, f"Automatisch meten mislukt: {error}")
            return
        if point is None:
            self._hint(self.auto_btn, "Geen schoen gevonden bij de plank. Meet handmatig of kies een ander frame.")
            return
        self.video.set_measure_point(point, auto=True)
        self._hint(self.auto_btn, "Voorstel geplaatst. Shift+klik verplaatst het meetpunt, Esc verwijdert het.")

    # ============================================================ network
    def _on_adapter_chosen(self, _idx: int) -> None:
        adapter = self.settings.selected_adapter()
        self.config.set("network_adapter", adapter)
        self.config.save()
        if adapter == self._applied_adapter:
            return
        box = QMessageBox(self)
        box.setWindowTitle("Netwerkkaart gewijzigd")
        box.setText("NDI gebruikt de nieuwe netwerkkaart pas na een herstart van VTO.")
        restart = box.addButton("Nu herstarten", QMessageBox.AcceptRole)
        box.addButton("Later", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is restart:
            self._restart_app()

    def _restart_app(self) -> None:
        args = sys.argv[1:] if getattr(sys, "frozen", False) else sys.argv
        QProcess.startDetached(sys.executable, args)
        self.close()
        QApplication.quit()

    # ================================================================ photo
    def _save_photo(self, full: bool) -> None:
        folder = self.config.get("save_folder", "")
        if not folder or not os.path.isdir(folder):
            QMessageBox.information(self, "Choose a folder",
                                    "Pick a save folder first (SAVE → Choose folder).")
            return
        image = self.video.snapshot_full() if full else self.video.snapshot_view()
        if image is None or image.isNull():
            self._set_status("Geen beeld om op te slaan.")
            return
        from ..core.naming import next_photo_path

        pictures = os.path.join(folder, "Pictures")
        os.makedirs(pictures, exist_ok=True)
        if self._review_mode and self._clip_path:
            base = os.path.splitext(os.path.basename(self._clip_path))[0]
        else:
            base = f"{self.prefix_edit.text().strip() or 'VTO_sprong'}_live"
        path = next_photo_path(pictures, base)
        if image.save(path, "PNG"):
            self._set_status(f"Foto bewaard: Pictures/{os.path.basename(path)}")
        else:
            self._set_status("Foto kon niet worden opgeslagen.")

    # ============================================================ stream deck
    def _connect_streamdeck(self) -> None:
        from ..hardware.streamdeck import StreamDeckJog

        if self.jog is None:
            self.jog = StreamDeckJog(self)
            self.jog.jog.connect(self._step_clip)
            self.jog.status.connect(self._set_status)
        self.jog.start()

    # ================================================================ folder
    def _choose_folder(self) -> None:
        start = self.config.get("save_folder", "") or os.path.expanduser("~")
        folder = QFileDialog.getExistingDirectory(self, "Choose save folder", start)
        if folder:
            self.config.set("save_folder", folder)
            self.config.save()
            self.settings.set_save_folder(folder)

    # ================================================================= misc
    def _set_status(self, msg: str) -> None:
        self.status_label.setText(msg)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        # Run the NDI discovery shortly after the window is first shown. This both
        # fills the NDI list and triggers the macOS 'Local Network' permission prompt.
        if self._ask_keys_on_show:          # decided at start-up (own profile active then)
            self._ask_keys_on_show = False
            QTimer.singleShot(0, self._ask_standard_keys)
        if not self._ndi_started:
            self._ndi_started = True
            QTimer.singleShot(300, self._start_ndi_scan)
            if (self.config.get("updates", {}) or {}).get("check_on_start", True):
                QTimer.singleShot(2500, lambda: getattr(self, "_closing", False) or self._check_updates())

    def closeEvent(self, event) -> None:
        self.closing.emit()
        self._closing = True
        self._stop_cam_monitor()
        self._stop_playback()
        if self._interp is not None:            # stop computing in-between frames
            self._interp.close()
            self._interp = None
        from .slowmo_dialog import SlowmoDialog

        for dlg in self.findChildren(SlowmoDialog):
            dlg.reject()                        # cancels a running export
        self._stop_capture()
        if self.jog is not None:
            self.jog.stop()
        if self._ndi_scan is not None and self._ndi_scan.isRunning():
            self._ndi_scan.wait(3000)
        if self._cam_scan is not None and self._cam_scan.isRunning():
            self._cam_scan.wait(3000)
        if self._auto_thread is not None and self._auto_thread.isRunning():
            self._auto_thread.wait(3000)
        if self._update_thread is not None and self._update_thread.isRunning():
            self._update_thread.wait(3000)
        self._persist_analysis()
        if self._scan_thread is not None and self._scan_thread.isRunning():
            self._scan_thread.wait(5000)
        if not self.config.get("atletieknu", {}).get("enabled"):
            self.config.set("athlete_text", self.athlete_combo.currentText().strip())
        self.up_next.close()
        self.results.close()
        self.config.save()
        super().closeEvent(event)
