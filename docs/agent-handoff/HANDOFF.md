# Handoff: where Jargon stands

Read this first, then [README.md](../../README.md) for how the app works.

## What Jargon is

Offline voice dictation for macOS, Linux (GNOME on Wayland: Ubuntu and NixOS) and
Windows. Press a hotkey, speak, press again; the text is typed at the cursor (or put on
the clipboard). The speech model is NVIDIA Parakeet TDT 0.6B v2, int8 ONNX via onnx-asr,
running on the CPU. Python 3.13 managed by uv, GPL-3.0-or-later.

## Status per platform

| Platform | Click-to-run app | Status |
|---|---|---|
| macOS | `packaging/build-macos.sh` → `dist/Jargon.dmg` (menu-bar app) | **Working** on macOS 27.3, including Parakeet. |
| Linux | `packaging/build-linux.sh` → `dist/Jargon-x86_64.AppImage` | The frozen app works; the AppImage step has **not been run** yet (needs Ubuntu). |
| Windows | `packaging/build-windows.ps1` → `dist/Jargon-Setup.exe` (tray app, Inno Setup) | **Written but never run on Windows.** Expect a fix or two on first build. |
| NixOS | `nix build`, Home Manager module `services.jargon` | Package builds and transcribes; the Home Manager module is untested on a real system. |

Tests: `uv run pytest` (64 passing), `uv run ruff check .`, `uv run ruff format .`.

## Settled decisions

- **Parakeet only.** Whisper was removed on purpose (Parakeet: 2.4% word errors versus
  6.4%, about 2.5× faster).
- **Toggle mode.** Hotkey press to start and press to stop. Sounds for feedback, plus the
  macOS menu and Windows tray.
- **Output.** Typing on macOS and Windows; clipboard on Linux (GNOME can't type into other
  apps; ydotool is optional).
- **Phrase mode is optional.** It's off by default; the menu item is "Type as I pause" and
  the config key is `phrase_mode`.
- **Runtime model.** A daemon on TCP 127.0.0.1:47811. The model unloads after 10 idle
  minutes and recordings are capped at 2 minutes. No network access at runtime; only
  `jargon download` fetches.
- **Unsigned builds, no paid developer accounts.** Each app is built on its own OS.
- **No CI.** No GitHub Actions; everything runs locally.
- **Keep code simple and clean.**

## Things learned the hard way

- **macOS 27.3 permissions.**
  - The Accessibility list only accepts Apple-designated assistive apps.
  - Typing permission now lives under **System & App Protection Override**.
  - Input Monitoring must be added by hand with **+**.
  - Unsigned rebuilds may need both permissions removed and re-added.
- **Python version.** onnxruntime has no wheels for Python 3.15; `.python-version` pins
  3.13.
- **NixOS onnxruntime.** The nixpkgs build enables OpenVINO, which crashes on this model,
  so `transcriber.py` forces `CPUExecutionProvider`.
- **PyInstaller paths.** The spec's `workpath` is `<--workpath>/jargon`, and relative
  paths resolve from the repo root.
- **Model cache.** Downloads leave a `.cache` folder inside the model directory; the build
  scripts delete it before bundling.

## Open items and ideas

1. **Windows first run.** Build with `build-windows.ps1`, install, and test the tray,
   hotkey, typing and phrase mode. Fix whatever breaks.
2. **Linux AppImage.** Run `./packaging/build-linux.sh` on Ubuntu and test that a
   double-click works.
3. **Windows shortcut.** Windows has no "Change shortcut…" menu item yet (macOS has one).
4. **Phrase pause length.** It's 0.7 s (`PHRASE_PAUSE_SECONDS` in `trim.py`). It
   could be longer or configurable.
