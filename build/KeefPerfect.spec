# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [('C:\\Users\\Administrator\\Pictures\\painel otimizar\\assets', 'assets')]
binaries = []
hiddenimports = ['ui', 'ui.app', 'ui.booster', 'ui.dashboard', 'ui.drivers', 'ui.login_screen', 'ui.power', 'ui.widgets', 'ui.fps', 'modules', 'modules.hardware', 'modules.system_control', 'modules.settings', 'license', 'license.client', 'license.config', 'license.fingerprint', 'customtkinter', 'psutil', 'wmi', 'pynvml', 'requests', 'winreg', 'pystray', 'pystray._win32', 'win32pdh', 'win32api', 'win32con', 'uuid', 'hashlib', 'hmac', 'platform', 'subprocess', 'threading', 'datetime', 'json', 'os', 'sys']
tmp_ret = collect_all('customtkinter')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['C:\\Users\\Administrator\\Pictures\\painel otimizar\\main.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['flask', 'sqlite3'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='KeefPerfect',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['C:\\Users\\Administrator\\Pictures\\painel otimizar\\assets\\icon.ico'],
)
