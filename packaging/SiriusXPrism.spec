# -*- mode: python ; coding: utf-8 -*-
# Build from the repository root:  pyinstaller --noconfirm packaging/SiriusXPrism.spec
import os
from pathlib import Path

ROOT = Path(SPECPATH).parent
SRC = ROOT / "src"
VENDOR = ROOT / "vendor"

a = Analysis(
    [str(ROOT / "packaging" / "launcher.py")],
    pathex=[str(SRC), str(VENDOR)],
    binaries=[],
    datas=[
        (str(SRC / "siriusx_prism" / "ui"), "ui"),
        (str(SRC / "siriusx_prism" / "release.json"), "."),
        (str(ROOT / "LICENSE.txt"), "."),
        (str(ROOT / "THIRD_PARTY_NOTICES.txt"), "."),
    ],
    hiddenimports=[
        "siriusx_prism.worker",            # supervised optimizer callback (spawned process)
        "keyring.backends.Windows",
        "webview.platforms.winforms",
        "webview.platforms.edgechromium",
    ],
    hookspath=[],
    runtime_hooks=[],
    # Not used by the desktop app; keeps the gateway server and test tooling out.
    excludes=["tkinter", "starlette", "uvicorn", "pytest", "siriusx_optimizer.gateway",
              "IPython", "matplotlib", "numpy"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SiriusXPrism",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,            # UPX-packed apps trigger antivirus false positives
    console=False,
    disable_windowed_traceback=True,
    icon=str(ROOT / "packaging" / "assets" / "SiriusXPrism.ico"),
    version=str(ROOT / "build" / "version_info.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="SiriusXPrism")
