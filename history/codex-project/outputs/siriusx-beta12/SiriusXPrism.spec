# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta12\\desktop.py'],
    pathex=['C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\work\\gateway-deps', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\work\\beta2-crypto-deps', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta12', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta11', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta10', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta9', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta8', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta7', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta6', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta5', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta4', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta3', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta2', 'C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx'],
    binaries=[],
    datas=[('C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\releases\\v0.1.0-beta.12\\bundle-data\\seed-state', 'seed-state'), ('C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\releases\\v0.1.0-beta.12\\bundle-data\\owner-state-locator.json', '.'), ('C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\releases\\v0.1.0-beta.12\\bundle-data\\STAGING_BUDGET_LEDGER.json', '.'), ('C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta5\\siriusx_beta5\\dashboard', 'siriusx_beta5/dashboard'), ('C:\\Users\\Admin\\Documents\\Codex\\2026-09-26\\https-chatgpt-com-share-6ab730e7-0e6c\\outputs\\siriusx-beta2\\siriusx_beta2\\PARENT_LEDGER_PIN.json', 'siriusx_beta2')],
    hiddenimports=['siriusx_beta3.worker'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SiriusXPrism',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='SiriusXPrism',
)
