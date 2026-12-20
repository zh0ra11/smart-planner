# -*- mode: python ; coding: utf-8 -*-
#
# PyInstaller spec-файл для Smart Planner 1.0
# by z.h.0.r.a
#
# Использование:
#   pyinstaller smart_planner.spec
#   pyinstaller smart_planner.spec --noconfirm
#
# Выходной файл: dist/SmartPlanner.exe (Windows)
#                dist/SmartPlanner       (Linux/macOS)
#
# Smoke-test (Windows, из корня проекта):
#   .venv-win315\Scripts\python.exe main.py --smoke-test
#   dist\SmartPlanner.exe --smoke-test
#   # Ожидаемый результат: код 0
#
# Smoke-test исходников на Linux:
#   QT_QPA_PLATFORM=offscreen QT_OPENGL=software \
#     .venv/bin/python main.py --smoke-test

import sys
import os
from pathlib import Path

# Корневая директория проекта
ROOT = Path(SPECPATH)  # noqa: F821  — переменная PyInstaller

# ─── Ресурсы для упаковки ────────────────────────────────────────────────────
datas = [
    # Иконки приложения
    (str(ROOT / 'resources' / 'icons'), 'resources/icons'),
]

# Только нужные Qt-плагины: platforms, imageformats, iconengines, styles.
try:
    import PySide6 as _PySide6
    _pyside_root = Path(_PySide6.__file__).parent
    for _sub in ('platforms', 'imageformats', 'iconengines', 'styles'):
        _dir = _pyside_root / 'plugins' / _sub
        if _dir.exists():
            datas.append((str(_dir), f'PySide6/plugins/{_sub}'))
except Exception:
    pass

# ─── Скрытые импорты (PySide6 плагины могут не подхватиться автоматически) ──
hiddenimports = [
    'PySide6.QtCore',
    'PySide6.QtGui',
    'PySide6.QtWidgets',
    'PySide6.QtSvg',
    'PySide6.QtXml',
    'PySide6.QtNetwork',
]

# ─── Исключения (уменьшают размер сборки) ───────────────────────────────────
excludes = [
    'matplotlib',
    'numpy',
    'scipy',
    'pandas',
    'PIL',
    'tkinter',
    'PyQt5',
    'PyQt6',
    'wx',
]

# Модули PySide6, которые приложению не нужны. Полный PySide6 (Addons/WebEngine)
# иначе раздувает onefile до ~170 МБ.
excludes += [
    'PySide6.Qt3DAnimation', 'PySide6.Qt3DCore', 'PySide6.Qt3DExtras',
    'PySide6.Qt3DInput', 'PySide6.Qt3DLogic', 'PySide6.Qt3DRender',
    'PySide6.QtBluetooth', 'PySide6.QtCharts', 'PySide6.QtConcurrent',
    'PySide6.QtDataVisualization', 'PySide6.QtDBus', 'PySide6.QtDesigner',
    'PySide6.QtHelp', 'PySide6.QtHttpServer', 'PySide6.QtLocation',
    'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets', 'PySide6.QtNfc',
    'PySide6.QtOpenGL', 'PySide6.QtOpenGLWidgets', 'PySide6.QtPdf',
    'PySide6.QtPdfWidgets', 'PySide6.QtPositioning', 'PySide6.QtPrintSupport',
    'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuick3D',
    'PySide6.QtQuickWidgets', 'PySide6.QtRemoteObjects', 'PySide6.QtScxml',
    'PySide6.QtSensors', 'PySide6.QtSerialPort', 'PySide6.QtSql',
    'PySide6.QtStateMachine', 'PySide6.QtSvgWidgets', 'PySide6.QtTest',
    'PySide6.QtTextToSpeech', 'PySide6.QtUiTools', 'PySide6.QtWebChannel',
    'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineQuick',
    'PySide6.QtWebEngineWidgets', 'PySide6.QtWebSockets', 'PySide6.QtWebView',
]

block_cipher = None

# Версия и описание файла доступны в свойствах .exe (только Windows)
version_file = str(ROOT / 'resources' / 'version_info.txt') if sys.platform == 'win32' else None

a = Analysis(
    [str(ROOT / 'main.py')],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

# Страховка: hooks PySide6 могут притащить лишние Qt-DLL и плагины.
_DROP_PREFIXES = (
    'PySide6\\Qt6WebEngine', 'PySide6\\Qt6Quick', 'PySide6\\Qt6Qml',
    'PySide6\\Qt63D', 'PySide6\\Qt6Multimedia', 'PySide6\\Qt6Charts',
    'PySide6\\Qt6DataVisualization', 'PySide6\\Qt6Pdf', 'PySide6\\Qt6Sql',
    'PySide6\\Qt6Designer', 'PySide6\\Qt6Location', 'PySide6\\Qt6Positioning',
    'PySide6\\Qt6Bluetooth', 'PySide6\\Qt6Nfc', 'PySide6\\Qt6Test',
    'PySide6\\Qt6Help', 'PySide6\\Qt6RemoteObjects', 'PySide6\\Qt6Scxml',
    'PySide6\\Qt6Sensors', 'PySide6\\Qt6Serial', 'PySide6\\Qt6StateMachine',
    'PySide6\\Qt6WebSockets', 'PySide6\\Qt6WebChannel', 'PySide6\\Qt6WebView',
    'PySide6\\Qt6Concurrent', 'PySide6\\Qt6DBus', 'PySide6\\Qt6OpenGL',
    'PySide6\\Qt6OpenGLWidgets', 'PySide6\\Qt6PrintSupport',
    'PySide6\\Qt6SvgWidgets', 'PySide6\\Qt6ShaderTools', 'PySide6\\Qt6Lottie',
    'PySide6\\Qt6CanvasPainter', 'PySide6\\avcodec', 'PySide6\\avformat',
    'PySide6\\avutil', 'PySide6\\swresample', 'PySide6\\swscale',
)
_KEEP_PLUGIN_DIRS = {'platforms', 'imageformats', 'iconengines', 'styles'}

def _keep_binary(entry):
    dest = entry[0].replace('/', '\\')
    return not dest.startswith(_DROP_PREFIXES)

def _keep_data(entry):
    dest = entry[0].replace('/', '\\')
    if dest.startswith('PySide6\\translations\\'):
        return False
    if dest.startswith('PySide6\\resources\\'):
        return False
    if dest.startswith('PySide6\\plugins\\'):
        parts = dest.split('\\')
        return len(parts) > 2 and parts[2] in _KEEP_PLUGIN_DIRS
    return not dest.startswith(_DROP_PREFIXES)

a.binaries = [e for e in a.binaries if _keep_binary(e)]
a.datas = [e for e in a.datas if _keep_data(e)]

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)  # noqa: F821

exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='SmartPlanner',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,             # GUI приложение (без консоли)
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    # Иконка приложения (Windows .ico)
    icon=(
        str(ROOT / 'resources' / 'icons' / 'app_icon.ico')
        if sys.platform == 'win32' else None
    ),
    # Метаданные Windows
    version=version_file,
)
