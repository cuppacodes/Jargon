# Working on Jargon: notes for coding agents

Last updated 10 December 2026. Read this first, then [README.md](README.md) for how
the app works.

## What Jargon is

Offline voice dictation for macOS, Linux (GNOME on Wayland: Ubuntu and NixOS) and
Windows. Press a hotkey, speak, press again; the text is put on the clipboard (or typed
at the cursor, if the user turns that on). The speech model is NVIDIA Parakeet TDT 0.6B
v2, int8 ONNX via onnx-asr, running on the CPU. Python 3.13 managed by uv, GPL-3.0-or-later.

## Status per platform

| Platform | Click-to-run app | Status |
|---|---|---|
| macOS | `packaging/build-macos.sh` → `dist/Jargon.dmg` (menu-bar app) | **Working** on macOS 27.3, including Parakeet. The build with the three menu settings is checked (menu, login item, transcription) but not yet used day to day. |
| Linux | `packaging/build-linux.sh` → `dist/Jargon-<arch>.AppImage` (top-bar icon) | **Working** on ARM (aarch64) in an Ubuntu 26.04 VM. Checked there: icon, pop-ups, dictation to the clipboard through a virtual microphone, and the three menu settings (clicked over D-Bus). The Intel/AMD (x86_64) AppImage has **not been built**. |
| Windows | `packaging/build-windows.ps1` → `dist/Jargon-Setup.exe` (tray app, Inno Setup) | **Written but never run on Windows.** Expect a fix or two on first build. |
| NixOS | `nix build`, Home Manager module `services.jargon` | Package builds and transcribes; the Home Manager module is untested on a real system. Not rebuilt since `dbus-fast` and `pillow` were added for the Linux icon. |

Tests: `uv run pytest` (91 on Linux; 84 on macOS, where the Linux icon tests are skipped), `uv run ruff check .`, `uv run ruff format .`.

## Settled decisions

- **Parakeet only.** Whisper was removed on purpose (Parakeet: 2.4% word errors versus
  6.4%, about 2.5× faster).
- **Toggle mode.** Hotkey press to start and press to stop. Sounds for feedback, plus an
  icon with a menu on all three systems.
- **Typing is opt-in.** Every system starts with the clipboard; "Type for me" in the
  menu turns typing on (`output = "type"`). macOS only asks for the typing permission then.
  Linux needs ydotool. If typing isn't possible, text is copied instead.
- **Phrase mode is optional and needs typing.** It's off by default (`phrase_mode`). The menu
  item "Type as I pause (may be less accurate)" is greyed out, and has no effect, unless "Type
  for me" is on. Keep the warning.
- **Start at login is a setting.** It's on by default (`start_at_login`). The packaged app
  applies it on every launch, so it also repairs itself when the app is moved.
- **Runtime model.** A daemon on TCP 127.0.0.1:47811. The model unloads after 10 idle
  minutes and recordings are capped at 2 minutes. No network access at runtime; only
  `jargon download` fetches.
- **Unsigned builds, no paid developer accounts.** Each app is built on its own OS.
- **No CI.** No GitHub Actions; everything runs locally.
- **Keep code simple and clean.**
- **Conventional Commits.** Every commit is `type(scope): summary`.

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
- **Settings during a recording.** Output settings are fixed when a recording starts and
  change from the next one; reading them live once repeated text.
- **A second copy exits quietly.** The port shows that Jargon is already running. On Linux a
  pop-up says so, because a double-click otherwise looks like nothing happened.
- **Locked screen on Linux.** `wl-copy` hangs while GNOME's screen is locked, so clipboard tests
  over SSH need the VM unlocked.
- **Linux icon.** It speaks StatusNotifierItem over D-Bus. Ubuntu shows it as is; plain GNOME
  needs the AppIndicator extension.

## Open items and ideas

1. **Windows first run.** Build with `build-windows.ps1`, install, and test the tray,
   hotkey, all three menu settings (start at login writes the same `Run` registry value as
   the installer) and the uninstaller. Fix whatever breaks.
2. **Linux on real hardware.** Build the x86_64 AppImage on an Intel/AMD Ubuntu machine. Not
   yet tried by hand on any Linux: opening the menu with the mouse, "Change shortcut…",
   pressing Ctrl+Alt+J, a real microphone, and typing with ydotool.
3. **NixOS.** Run `nix build` again and try the Home Manager module on a real system.
4. **Windows shortcut.** Windows has no "Change shortcut…" menu item yet (macOS has one).
5. **Phrase pause length.** It's 0.7 s (`PHRASE_PAUSE_SECONDS` in `trim.py`). It
   could be longer or configurable.
