# Jargon

Offline voice dictation for **Windows**, **macOS** and **Linux (GNOME on Wayland)**, powered by
NVIDIA's open-weight [Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2)
speech model (via [onnx-asr](https://github.com/istupakov/onnx-asr)). Runs on the CPU;
nothing you say ever leaves your machine.

Press a shortcut, hear a beep, speak, press it again. The text is typed where your
cursor is (Windows, macOS) or put on your clipboard (Linux).

## How it works

```
shortcut ──► jargon toggle ──TCP 127.0.0.1──► jargon daemon
                                                 │
            mic ──► Recorder ──► trim silence ──► Transcriber ──► Output
                                                (Parakeet)    (clipboard / typing)
```

- `jargon daemon` runs in the background, started at login. It loads the model while you
  speak and unloads it after 10 idle minutes.
- On **Linux**, a GNOME keyboard shortcut runs `jargon toggle`. On **Windows** and **macOS**,
  the daemon listens for the hotkey itself.
- The daemon never touches the network. Models are fetched only by `jargon download`.

### Speed and memory

Benchmarked on 25 LibriSpeech clips (206 s of speech), 4 CPU threads, x86: 2.4% word
errors, 15× realtime, text ready ~0.5 s after you stop, ~1.7 GB RAM while loaded.
The model unloads after 10 idle minutes (RAM drops to ~120 MB) and reloads while you
start speaking.

### Phrase by phrase (optional)

With `phrase_mode = true` (on macOS: **Type as I pause** in the menu), Jargon transcribes
each phrase as soon as you pause for ~0.7 s, while you keep talking. With typing output,
each phrase appears as you go (~0.6 s after the pause); with the clipboard, everything
is copied at the end, but the wait after stopping is shorter. Each phrase has less
context, so accuracy can drop slightly.

**Requirements:** 4 CPU cores, 6 GB RAM, a microphone, Python 3.11+ (installed for you by
[uv](https://docs.astral.sh/uv/)).

## Get the app

Jargon ships as a click-to-run app with the speech model built in: no Python, no
download step, no terminal.

| | File | First launch |
|---|---|---|
| **macOS** | `Jargon.dmg` | Drag Jargon to Applications and open it. It's unsigned, so macOS blocks the first launch: open **System Settings → Privacy & Security** and click **Open Anyway**. Jargon then explains the permissions it needs (see below). A 🎙 appears in the menu bar. |
| **Windows** | `Jargon-Setup.exe` | Double-click it. It's unsigned, so Windows SmartScreen may warn you: click **More info → Run anyway**. It installs for your user only (no admin prompt), adds Jargon to the Start menu and to startup, and starts it. A microphone icon appears in the system tray (click **^** next to the clock if it's hidden). Uninstall from **Settings → Apps**. |
| **Linux** | `Jargon-x86_64.AppImage` | Make it executable (right-click → Properties → *Executable as Program*) and double-click. It adds itself to login items and binds **Ctrl+Alt+J** in GNOME. A pop-up says Jargon is running, and a microphone icon appears in the top bar (plain GNOME, e.g. on NixOS, needs the *AppIndicator* extension for the icon). |

Jargon starts at login from then on. Press the hotkey (**Ctrl+Option+J** on macOS,
**Ctrl+Alt+J** on Windows and Linux), speak, press again.

A short high chime means the text is ready: typed, or on the clipboard.

**macOS permissions.** In **System Settings → Privacy & Security**, add Jargon by hand
(click **+**, choose Jargon from Applications, turn it on), then quit Jargon from its
menu and open it again:

- **Input Monitoring:** needed for the shortcut.
- **System & App Protection Override** (macOS 27.3 and later; **Accessibility** on
  older versions): needed to type for you. Without it, text goes to the clipboard and
  the menu says *Copied — press ⌘V to paste*. Since 27.3 the Accessibility list only
  accepts assistive apps approved by Apple, so Jargon can't be added there.

The menu's **Permissions…** item checks them and opens the right pages. Unsigned apps
may need these granted again after you rebuild or update Jargon.

On Windows and Linux, the icon turns red while recording and amber while transcribing; its
menu works like the one on macOS (with the clipboard, **Type as I pause** is called
**Transcribe as I pause**). On Windows, if no text appears, check
**Settings → Privacy & security → Microphone → Let desktop apps access your microphone**.

**Changing the shortcut:** on macOS, use **Change shortcut…** in the menu (e.g.
`cmd+shift+space`). On Windows, set `hotkey` in the config file (see
[Configuration](#configuration)) and restart Jargon. On Linux, change *Jargon dictation* in GNOME Settings → Keyboard →
Custom Shortcuts.

### Building the apps

Each app is built on its own OS (the builds can't cross-compile):

```sh
./packaging/build-macos.sh    # on a Mac   → dist/Jargon.dmg
./packaging/build-linux.sh    # on Ubuntu  → dist/Jargon-x86_64.AppImage
```

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build-windows.ps1   # → dist\Jargon-Setup.exe
```

All need [uv](https://docs.astral.sh/uv/); the Windows build installs it, and
[Inno Setup](https://jrsoftware.org/isinfo.php) for the installer, if they're missing. The Linux build also needs
`sudo apt install libportaudio2 wl-clipboard`. The AppImage runs on distributions at least
as new as the one it was built on.

Check any install with `jargon transcribe some-recording.wav`.

## Install from source (command line)

### Ubuntu

```sh
git clone <this repo> && cd jargon
./packaging/install-ubuntu.sh
```

This installs PortAudio and wl-clipboard, installs Jargon with uv, downloads the model,
enables a systemd user service and binds **Ctrl+Alt+J** in GNOME.

### NixOS (Home Manager)

```nix
# flake.nix inputs
jargon.url = "git+ssh://git@github.com/<you>/jargon";

# home-manager configuration
imports = [ inputs.jargon.homeManagerModules.default ];
services.jargon.enable = true;
services.jargon.settings = { output = "clipboard"; };
```

The model is pinned by hash in [`nix/models.nix`](nix/models.nix); no `jargon download`
needed. Bind the shortcut yourself in *Settings → Keyboard → Custom Shortcuts* with the
command `jargon toggle`.

### Windows

```powershell
git clone <this repo>; cd jargon
powershell -ExecutionPolicy Bypass -File packaging\install-windows.ps1
```

This installs Jargon with uv, downloads the model and adds a Startup-folder shortcut.
The hotkey is **Ctrl+Alt+J**.

### macOS

```sh
git clone <this repo> && cd jargon
./packaging/install-macos.sh
```

This installs Jargon with uv, downloads the model and adds a login agent. The hotkey is
**Ctrl+Option+J**.

**macOS permissions:** on startup Jargon asks macOS for **Accessibility** and **Input
Monitoring**, and macOS asks for **Microphone** access on the first recording. Each shows a
pop-up: click *Open System Settings* and turn on the switch next to the entry (named
`python3`, `jargon` or `Terminal`). Then restart Jargon:
`launchctl kickstart -k gui/$(id -u)/com.jargon.daemon`. Until then the hotkey does
nothing, or every recording is silent (error tone).

If no pop-up appears, run Jargon from Terminal instead
(`launchctl bootout gui/$(id -u)/com.jargon.daemon`, then `~/.local/bin/jargon daemon`)
and grant the permissions to Terminal.

## Typing directly on Linux (optional)

GNOME doesn't let apps type into other windows, so Linux defaults to the clipboard
(press Ctrl+V after the beep). To have text typed for you, set up
[ydotool](https://github.com/ReimuNotMoe/ydotool), which works at the kernel level:

- **NixOS:** `programs.ydotool.enable = true;` and add yourself to the `ydotool` group.
- **Ubuntu:** `sudo apt install ydotool`, then run `ydotoold` with access to `/dev/uinput`.

Then set `output = "type"`. ydotool assumes a US keyboard layout.

## Configuration

Optional. Create `~/.config/jargon/config.toml` (Linux, macOS) or
`%APPDATA%\jargon\config.toml` (Windows). Every key is optional:

```toml
phrase_mode = false         # transcribe and type each phrase when you pause
threads = 4                 # CPU threads for transcription
output = "clipboard"        # "clipboard" or "type" (Windows/macOS default: "type")
idle_unload_minutes = 10    # free the model's RAM after this; 0 = keep it loaded
max_record_seconds = 120    # recording stops itself after this
port = 47811                # local port between `jargon toggle` and the daemon
input_device = ""           # microphone name; empty = system default
sounds = true               # start/stop/error beeps
hotkey = "<ctrl>+<alt>+j"   # Windows/macOS (<alt> is Option); Linux uses a GNOME shortcut
```

After changing settings, restart the daemon
(`systemctl --user restart jargon`; on macOS
`launchctl kickstart -k gui/$(id -u)/com.jargon.daemon`; on Windows, quit Jargon from its
tray icon and open it from the Start menu).

## Sounds

| Sound | Meaning |
|---|---|
| rising beep | recording started |
| falling beep | recording stopped, transcribing |
| short high chime | text is ready (typed, or on the clipboard) |
| low double tone | something went wrong (nothing heard, no model, no mic, daemon not running) |

Details are in the log: `~/.local/share/jargon/jargon.log` (Linux, macOS) or
`%LOCALAPPDATA%\jargon\jargon.log` (Windows).

## Troubleshooting

- **Error tone on every press:** check `jargon status`. If the daemon isn't running, see
  the log or `journalctl --user -u jargon`.
- **Clipboard stays empty on Linux:** the service may not see your Wayland session. Run
  `systemctl --user import-environment WAYLAND_DISPLAY` and restart the service.
- **`PortAudio library not found`:** `sudo apt install libportaudio2`.
- **macOS: hotkey does nothing / always the error tone:** a permission is missing; see the
  macOS install section above.

## Development

```sh
uv sync                 # create .venv with all dependencies
uv run pytest           # unit tests (no microphone or model needed)
uv run ruff check .     # lint
uv run ruff format .    # format
uv run jargon daemon    # run from source
```

On NixOS, `nix develop` gives a shell with uv and PortAudio. `nix build` builds the package.

Picking up the work with a new agent? Start with
[docs/agent-handoff/HANDOFF.md](docs/agent-handoff/HANDOFF.md).

### Code layout

| Module | Responsibility |
|---|---|
| `cli.py` | Commands; wires the parts together |
| `daemon.py` | State machine: idle → recording → transcribing |
| `audio.py` | Microphone capture |
| `trim.py` | Loudness-based silence trimming |
| `transcriber.py` | Model loading, unloading, transcription, download |
| `output.py` | Clipboard and typing |
| `feedback.py` | Beeps |
| `ipc.py` | Localhost protocol between `toggle` and the daemon |
| `hotkey.py` | Global hotkey (Windows, macOS) |
| `config.py` | Config file and paths |
| `autosetup.py` | Packaged app's first-launch setup (login item, GNOME shortcut) |
| `menubar_macos.py` | macOS menu-bar icon |
| `tray_windows.py` | Windows system-tray icon |
| `tray_linux.py` | Linux top-bar icon |
| `tray_icon.py` | Microphone drawing and wording the Windows and Linux icons share |
| `notify_linux.py` | Linux "Jargon is running" pop-up |

`daemon.py` depends only on small interfaces, so swapping the speech model
or adding a tray icon for another desktop means adding a class, not rewriting the flow.

## License

Jargon is [GPL-3.0-or-later](LICENSE).

Model: [Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) by NVIDIA,
licensed [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) (ONNX export by
[istupakov](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx)).
