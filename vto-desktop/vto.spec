# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for VTO.

Builds a windowed app from main.py. On macOS this produces VTO.app (see build_dmg.sh).
On Windows the same spec produces VTO.exe (see the Windows build notes in README).

NDI note: the NDI runtime (libndi.dylib on macOS / Processing.NDI.Lib.x64.dll on Windows)
is loaded by cyndilib. If you ship NDI, place the runtime next to the app or install the
NDI Tools/runtime on the target machine, and add it to `binaries` below.
"""
import os
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules

sys.path.insert(0, SPECPATH)
from vto.version import get_version, parse_version  # noqa: E402  (reads vto/_build_info.py)

VTO_VERSION = get_version()
VTO_SHORT_VERSION = ".".join(str(n) for n in parse_version(VTO_VERSION)[0])
# Apple wants CFBundleVersion as numbers only: 0.1.0-dev.17 -> 0.1.0.17
_dev_numbers = [str(p) for p in parse_version(VTO_VERSION)[1] if isinstance(p, int)]
VTO_BUNDLE_VERSION = ".".join([VTO_SHORT_VERSION] + _dev_numbers[:1])

block_cipher = None

datas = [(os.path.join(SPECPATH, "assets", "vto_icon.png"), "assets"),  # window / taskbar icon
         (os.path.join(SPECPATH, "assets", "atletiek_events.png"), "assets")]  # logo: top bar + start screen
ICON_WIN = os.path.join(SPECPATH, "assets", "vto.ico")
ICON_MAC = os.path.join(SPECPATH, "assets", "vto.icns")
binaries = []
# Every vto module is bundled automatically, so new modules never get left out.
hiddenimports = collect_submodules("vto") + [
    "numpy",
    "cv2",
    "requests",
    "openpyxl",
    "psutil",
    "sqlite3",
    "hid",
    "PIL",
    "StreamDeck.Transport.LibUSBHIDAPI",
]
# Packages with native libraries / data files: take everything they ship.
for _pkg in ("cyndilib", "StreamDeck"):
    _d, _b, _h = collect_all(_pkg)
    datas += _d
    binaries += _b
    hiddenimports += _h

# AI frame interpolation (RIFE ncnn-Vulkan), fetched by tools/fetch_rife.sh in CI.
_rife = os.path.join(SPECPATH, "rife")
if os.path.isdir(_rife):
    for _f in os.listdir(_rife):
        _p = os.path.join(_rife, _f)
        if os.path.isfile(_p):
            binaries.append((_p, "rife"))
    datas.append((os.path.join(_rife, "rife-v4.6"), os.path.join("rife", "rife-v4.6")))

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VTO",
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon=ICON_WIN if sys.platform.startswith("win") else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="VTO",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="VTO.app",
        icon=ICON_MAC,
        bundle_identifier="com.vto.videotakeoff",
        info_plist={
            "NSCameraUsageDescription": "VTO needs the camera / capture device to show the live feed.",
            "NSAppSleepDisabled": True,
            "NSLocalNetworkUsageDescription": "VTO finds and connects to NDI cameras, RTSP streams and the ZowieCam on your local network.",
            # Declaring the Bonjour service types makes macOS show the
            # 'Local Network' permission prompt and lists VTO under
            # System Settings > Privacy & Security > Local Network.
            "NSBonjourServices": [
                "_ndi._tcp",
                "_ndi._udp",
            ],
            "NSHighResolutionCapable": True,
            "CFBundleShortVersionString": VTO_SHORT_VERSION,
            "CFBundleVersion": VTO_BUNDLE_VERSION,
            # Pinned wheels (numpy/opencv on the macOS 15 runners) need macOS 14+.
            "LSMinimumSystemVersion": "14.0",
        },
    )
