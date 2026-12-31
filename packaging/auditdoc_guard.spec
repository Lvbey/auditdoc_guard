# -*- mode: python ; coding: utf-8 -*-
"""AuditDoc Guard PyInstaller 打包配置（Windows 10/11 x64，SRS 第十六章 / 第二十章阶段五）。

采用 onedir（目录分发）+ Inno Setup 安装包模式，避免 onefile 每次启动解压导致超过 5 秒启动目标（SRS 18）。
"""

from pathlib import Path

block_cipher = None
PROJECT_ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(PROJECT_ROOT / "rules" / "profiles"), "rules/profiles"),
    (str(PROJECT_ROOT / "reports" / "report_template"), "reports/report_template"),
    (str(PROJECT_ROOT / "assets"), "assets"),
    (str(PROJECT_ROOT / "LIMITATIONS.md"), "."),
    (str(PROJECT_ROOT / "docs" / "USER_MANUAL.md"), "docs"),
    (str(PROJECT_ROOT / "docs" / "PLUGIN_GUIDE.md"), "docs"),
    (str(PROJECT_ROOT / "packaging" / "plugin_examples"), "plugin_examples"),
]

hiddenimports = [
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "lxml._elementpath",
    "lxml.etree",
    "docx",
    "yaml",
    "openpyxl",
    "jinja2",
    "sqlite3",
    "pypdf",
]

a = Analysis(
    [str(PROJECT_ROOT / "app" / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "scipy"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AuditDocGuard",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch="x86_64",
    icon=str(PROJECT_ROOT / "assets" / "auditdoc_guard.ico"),
    version=str(PROJECT_ROOT / "packaging" / "version_info.txt"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="AuditDocGuard",
)
