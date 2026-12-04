# PyInstaller recipe for the Windows-only offline release folder.
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs

datas = []
for package in ("config", "mediapipe", "vosk", "sounddevice"):
    try:
        datas += collect_data_files(package)
    except Exception:
        pass

binaries = []
for package in ("mediapipe", "cv2", "vosk", "sounddevice"):
    try:
        binaries += collect_dynamic_libs(package)
    except Exception:
        pass

hiddenimports = [
    "mediapipe.python.solutions.hands",
    "mediapipe.python.solutions.hands_connections",
    "mediapipe.python.solutions.drawing_utils",
    "mediapipe.python.solutions.face_mesh",
    "mediapipe.python.solutions.face_mesh_connections",
    "cv2",
    "vosk",
    "sounddevice",
    "pyautogui",
    "keyboard",
    "pyttsx3.drivers.sapi5",
    "comtypes",
    "uiautomation",
    "uiautomation.uiautomation",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "shiboken6",
]

# Speech engines are imported lazily by the app. Collect their data and hidden
# modules explicitly so the portable package can use them without Python installed.
for package in ("faster_whisper", "ctranslate2", "av", "piper", "onnxruntime"):
    try:
        package_datas, package_binaries, package_imports = collect_all(package)
        datas += package_datas
        binaries += package_binaries
        hiddenimports += package_imports
    except Exception:
        # Optional engines remain graceful fallbacks when not installed at build time.
        pass

a = Analysis(
    ["app.py"],
    pathex=[SPECPATH],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "scipy", "torch", "tensorflow", "matplotlib", "tkinter", "_tkinter"],
    noarchive=False,
    optimize=1,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="OfflineAAC",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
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
    upx=False,
    upx_exclude=["ctranslate2*.dll", "onnxruntime*.dll", "piper_phonemize*.dll", "espeak-ng.dll"],
    name="OfflineAAC",
)
