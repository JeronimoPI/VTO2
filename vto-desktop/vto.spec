# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for VTO.

Builds a windowed app from main.py. On macOS this produces VTO.app (see build_dmg.sh).
On Windows the same spec produces VTO.exe (see the Windows build notes in README).

NDI note: the NDI runtime (libndi.dylib on macOS / Processing.NDI.Lib.x64.dll on Windows)
is loaded by cyndilib. If you ship NDI, place the runtime next to the app or install the
NDI Tools/runtime on the target machine, and add it to `binaries` below.
"""
import sys

block_cipher = None

datas = []
binaries = []
hiddenimports = [
    "cyndilib",
    "StreamDeck",
    "StreamDeck.Transport.LibUSBHIDAPI",
    "psutil",
]

a = Analysis(
    ["main.py"],
    pathex=[],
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
        icon=None,
        bundle_identifier="com.vto.videotakeoff",
        info_plist={
            "NSCameraUsageDescription": "VTO needs the camera / capture device to show the live feed.",
            "NSLocalNetworkUsageDescription": "VTO finds and connects to NDI cameras, RTSP streams and the ZowieCam on your local network.",
            # Declaring the Bonjour service types makes macOS show the
            # 'Local Network' permission prompt and lists VTO under
            # System Settings > Privacy & Security > Local Network.
            "NSBonjourServices": [
                "_ndi._tcp",
                "_ndi._udp",
            ],
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
        },
    )
