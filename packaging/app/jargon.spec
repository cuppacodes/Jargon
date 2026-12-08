# PyInstaller recipe for the click-to-run app (macOS .app, Linux folder for the AppImage).
# Run through packaging/build-macos.sh or packaging/build-linux.sh, which set JARGON_MODEL_DIR.
import os
import sys

from PyInstaller.utils.hooks import collect_all

here = os.path.dirname(os.path.abspath(SPEC))
# Relative paths are relative to where the build runs (the repo root), not this file.
model_dir = os.path.abspath(os.environ["JARGON_MODEL_DIR"])  # e.g. build/macos/models/...
model_name = os.path.basename(model_dir)
is_mac = sys.platform == "darwin"

datas = [(model_dir, f"models/{model_name}")]
binaries = []
hiddenimports = []
for package in ("ctranslate2", "faster_whisper", "tokenizers", "onnx_asr", "onnxruntime"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h

runtime_hooks = []
if is_mac:
    hiddenimports += ["pynput.keyboard._darwin", "pynput.mouse._darwin"]
else:
    binaries += [
        (os.environ["JARGON_PORTAUDIO"], "."),
        (os.environ["JARGON_WL_COPY"], "bin"),
    ]
    runtime_hooks.append(os.path.join(here, "runtime_hook_linux.py"))

a = Analysis(
    [os.path.join(here, "entry.py")],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    runtime_hooks=runtime_hooks,
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="jargon", console=not is_mac)
app_dir = COLLECT(exe, a.binaries, a.datas, name="jargon")

if is_mac:
    BUNDLE(
        app_dir,
        name="Jargon.app",
        bundle_identifier="com.cuppacodes.jargon",
        info_plist={
            "CFBundleName": "Jargon",
            "CFBundleShortVersionString": "0.1.0",
            "LSUIElement": True,  # menu-bar app, no Dock icon
            "NSMicrophoneUsageDescription": "Jargon listens while you dictate. "
            "Audio never leaves your Mac.",
        },
    )
