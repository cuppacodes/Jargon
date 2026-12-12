# PyInstaller recipe for the click-to-run app (macOS .app, folders for the AppImage and the
# Windows installer). Run through packaging/build-*.sh or build-windows.ps1, which set
# JARGON_MODEL_DIR.
import os
import sys

from PyInstaller.utils.hooks import collect_all

here = os.path.dirname(os.path.abspath(SPEC))
# Relative paths are relative to where the build runs (the repo root), not this file.
model_dir = os.path.abspath(os.environ["JARGON_MODEL_DIR"])  # e.g. build/macos/models/...
model_name = os.path.basename(model_dir)
is_mac = sys.platform == "darwin"
is_windows = sys.platform == "win32"
is_linux = not (is_mac or is_windows)

datas = [
    (model_dir, f"models/{model_name}"),
    (os.path.join(here, "..", "..", "src", "jargon", "voices"), "jargon/voices"),  # read aloud
]
binaries = []
hiddenimports = []
for package in ("onnx_asr", "onnxruntime", "tokenizers", *(["dbus_fast"] if is_linux else [])):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

runtime_hooks = []
icon = None
if is_mac:
    from jargon.icons import app_icon

    hiddenimports += ["pynput.keyboard._darwin", "pynput.mouse._darwin"]
    icon = os.path.join(workpath, "jargon.png")  # PyInstaller turns it into an .icns
    app_icon(1024).save(icon)
elif is_windows:
    from jargon.icons import app_icon

    hiddenimports += ["pynput.keyboard._win32", "pynput.mouse._win32", "pystray._win32"]
    icon = os.path.join(workpath, "jargon.ico")
    app_icon(256).save(icon, sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])
else:
    binaries += [
        (os.environ["JARGON_PORTAUDIO"], "."),
        (os.environ["JARGON_WL_COPY"], "bin"),
        (os.environ["JARGON_WL_PASTE"], "bin"),  # reads the selection aloud
    ]
    runtime_hooks.append(os.path.join(here, "runtime_hook_linux.py"))

a = Analysis(
    [os.path.join(here, "entry.py")],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    runtime_hooks=runtime_hooks,
    excludes=[] if is_windows else ["tkinter"],  # Windows draws its Change shortcut box with it
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="jargon",
    console=not (is_mac or is_windows),  # Linux keeps a console for `jargon toggle` output
    icon=icon,
)
app_dir = COLLECT(exe, a.binaries, a.datas, name="jargon")

if is_mac:
    BUNDLE(
        app_dir,
        name="Jargon.app",
        icon=icon,
        bundle_identifier="com.cuppacodes.jargon",
        info_plist={
            "CFBundleName": "Jargon",
            "CFBundleShortVersionString": "0.1.0",
            "LSUIElement": True,  # menu-bar app, no Dock icon
            "NSMicrophoneUsageDescription": "Jargon listens while you dictate. "
            "Audio never leaves your Mac.",
        },
    )
