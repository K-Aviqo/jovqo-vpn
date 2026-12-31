# -*- mode: python ; coding: utf-8 -*-
"""JOVQO VPN v4.3.4 PyInstaller 单文件 EXE 瘦身打包配置（作者：JOVQO）。

瘦身策略：
- 剔除运行时无需加载的开发文档（docs/PORTING_MACOS_ANDROID.md）与全部未使用的 Qt / 标准库子模块；
- 保持 upx=False：禁用 UPX 壳压缩，避免 Windows Defender / 商业杀软启发式误报。
"""

from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent

block_cipher = None

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        (str(ROOT / "assets" / "jovqo.ico"), "assets"),
        (str(ROOT / "assets" / "jovqo.png"), "assets"),
        (str(ROOT / "assets" / "check.png"), "assets"),
        (str(ROOT / "config" / "nodes.example.json"), "config"),
    ],
    hiddenimports=[
        "segno",
        "cryptography",
        "cryptography.hazmat.primitives.ciphers.aead",
        "cryptography.hazmat.primitives.kdf.pbkdf2",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "unittest",
        "pydoc",
        "doctest",
        "pdb",
        "difflib",
        "sqlite3",
        "xmlrpc",
        "multiprocessing",
        "asyncio",
        "PIL",
        # Optional QR-scan engine: loaded dynamically only if installed locally, never bundled.
        "cv2",
        "numpy",
        "pyzbar",
        # Unused Qt modules (app uses QtCore/QtGui/QtWidgets only).
        "PySide6.QtNetwork",
        "PySide6.QtNetworkAuth",
        "PySide6.QtQml",
        "PySide6.QtQuick",
        "PySide6.QtQuick3D",
        "PySide6.QtQuickWidgets",
        "PySide6.QtWebEngineCore",
        "PySide6.QtWebEngineWidgets",
        "PySide6.QtMultimedia",
        "PySide6.QtMultimediaWidgets",
        "PySide6.QtSpatialAudio",
        "PySide6.Qt3DCore",
        "PySide6.Qt3DRender",
        "PySide6.Qt3DInput",
        "PySide6.Qt3DLogic",
        "PySide6.Qt3DExtras",
        "PySide6.Qt3DAnimation",
        "PySide6.QtCharts",
        "PySide6.QtConcurrent",
        "PySide6.QtDBus",
        "PySide6.QtDataVisualization",
        "PySide6.QtHttpServer",
        "PySide6.QtLocation",
        "PySide6.QtPdf",
        "PySide6.QtPdfWidgets",
        "PySide6.QtPositioning",
        "PySide6.QtSensors",
        "PySide6.QtSerialPort",
        "PySide6.QtBluetooth",
        "PySide6.QtNfc",
        "PySide6.QtSql",
        "PySide6.QtTest",
        "PySide6.QtXml",
        "PySide6.QtSvg",
        "PySide6.QtSvgWidgets",
        "PySide6.QtOpenGL",
        "PySide6.QtOpenGLWidgets",
        "PySide6.QtPrintSupport",
        "PySide6.QtDesigner",
        "PySide6.QtHelp",
        "PySide6.QtUiTools",
        "PySide6.QtRemoteObjects",
        "PySide6.QtScxml",
        "PySide6.QtStateMachine",
        "PySide6.QtTextToSpeech",
        "PySide6.QtWebChannel",
        "PySide6.QtWebSockets",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="JOVQO VPN",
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
    icon=str(ROOT / "assets" / "jovqo.ico"),
    version=str(ROOT / "build" / "version_info.txt"),
)
