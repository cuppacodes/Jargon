# Jargon

Offline voice dictation for **Windows**, **macOS** and **Linux (GNOME on Wayland)**, powered by
NVIDIA's open-weight [Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2)
speech model (via [onnx-asr](https://github.com/istupakov/onnx-asr)). Runs on the CPU;
nothing you say ever leaves your machine.

Press a shortcut, hear a beep, speak, press it again. The text is put on your clipboard,
ready to paste. If you'd rather have it typed where your cursor is, turn on
**Type for me** in Jargon's menu.

## How it works

```
shortcut ──► jargon toggle ──TCP 127.0.0.1──► jargon daemon
                                                 │
            mic ──► Recorder ──► even out ───► Transcriber ──► Output
                                                (Parakeet)    (clipboard / typing)
```

- `jargon daemon` runs in the background (the app runs it inside itself). Neither starts at
  login unless you ask: tick **Start at login** in the app's menu, or install from source
  with `--start-at-login`. It loads the model while you speak and unloads it after 10 idle
  minutes.
- On **Windows** and **macOS** the app listens for its hotkeys itself. On **Linux** it makes a
  GNOME keyboard shortcut for each, which sends `jargon key ctrl+alt+j` (the command-line
  install: bind `jargon toggle` yourself).
- The daemon never touches the network. Models are fetched only by `jargon download`.

### Speed and memory

Benchmarked on 25 LibriSpeech clips (206 s of speech), 4 CPU threads, x86: 2.4% word
errors, 15× realtime, text ready ~0.5 s after you stop, ~1.7 GB RAM while loaded.
The model unloads after 10 idle minutes (RAM drops to ~120 MB) and reloads while you
start speaking.

### Phrase by phrase (optional)

With **Type as I pause** on, Jargon types each phrase as soon as you pause for ~0.7 s
(it appears ~0.6 s after the pause), while you keep talking. It's only available while
**Type for me** is on.

**It may be less accurate.** The model uses the words around a word to work out what you
said. Transcribing each phrase on its own gives it less to go on, and a pause in the middle
of a sentence splits that sentence in two. For the best accuracy, leave it off.

**Requirements:** 4 CPU cores, 6 GB RAM, a microphone, Python 3.11+ (installed for you by
[uv](https://docs.astral.sh/uv/)).

## Get the app

Jargon ships as a click-to-run app with the speech model built in: no Python, no
download step, no terminal.

| | File | First launch |
|---|---|---|
| **macOS** | `Jargon.dmg` | Drag Jargon to Applications and open it. It's unsigned, so macOS blocks the first launch: open **System Settings → Privacy & Security** and click **Open Anyway**. A microphone icon appears in the menu bar. |
| **Windows** | `Jargon-Setup.exe` | Double-click it. It's unsigned, so Windows SmartScreen may warn you: click **More info → Run anyway**. It installs for your user only (no admin prompt), adds Jargon to the Start menu, and starts it. A microphone icon appears in the system tray (click **^** next to the clock if it's hidden). Uninstall from **Settings → Apps**. |
| **Linux** | `Jargon-x86_64.AppImage` | Make it executable (right-click → Properties → *Executable as Program*) and double-click. It binds **Ctrl+Alt+J** in GNOME. A pop-up says Jargon is running, and a microphone icon appears in the top bar (plain GNOME, e.g. on NixOS, needs the *AppIndicator* extension for the icon). |

Press the hotkey (**Ctrl+Option+J** on macOS,
**Ctrl+Alt+J** on Windows and Linux), speak, press again.

A short high chime means the text is ready: on the clipboard, or typed.

### Settings in the menu

Click Jargon's icon to switch these on or off. Each change is saved; the first two apply
from the next dictation.

| Setting | At first | What it does |
|---|---|---|
| **Type for me** | off | Types the text where your cursor is instead of copying it. macOS needs an extra permission for this (below); Linux needs [ydotool](#typing-directly-on-linux-optional). Without them, text is still copied. |
| **Type as I pause** | off | Types each phrase when you pause; [may be less accurate](#phrase-by-phrase-optional). Greyed out unless **Type for me** is on. |
| **Keep recent dictations** | off | Keeps your last 10 dictations in memory (never on disk) under **Recent** in the menu; choosing one copies it. **Ctrl+Alt+H** (**Ctrl+Option+H** on macOS) delivers the latest again, the way a new dictation would be. Turning it off forgets them. |
| **Start at login** | off | Opens Jargon when you log in to your computer. |
| **Insights → Keep insights** | off | Counts the words you speak, your dictations and the time spent speaking, per day; never the text. **Show insights…** opens a page in your browser: today, the last 7 days and all time, words per minute (pauses included), time saved against typing at 40 words per minute, and a chart of words per day. **Reset insights…** deletes the counts. They are kept in `insights.json` in Jargon's data folder. |

**macOS permissions.** macOS asks for the **microphone** the first time you dictate. The
shortcut needs no permission. **Type for me** needs one more, which you add by hand: in
**System Settings → Privacy & Security → System & App Protection Override** (macOS 27.3 and
later; **Accessibility** on older versions), click **+**, choose Jargon from Applications and
turn it on. Then quit Jargon from its menu and open it again. Until then, text goes to the
clipboard and the menu says *Copied — press ⌘V to paste*.

The menu's **Permissions…** item checks this and opens System Settings. Unsigned apps may
need it granted again after you rebuild or update Jargon.

The app works the same way everywhere: the icon turns red while recording and amber while
transcribing, and its menu has the same items and wording on every system. On
Windows, if no text appears, check
**Settings → Privacy & security → Microphone → Let desktop apps access your microphone**.

**Dictate to a new note:** press **Ctrl+Alt+N** (**Ctrl+Option+N** on macOS), speak, press
it again. The text is saved as a new Markdown file, named after the date and time, in
`Documents/Jargon Notes`, and opened in your editor. **Open notes folder** in the menu shows
them. Linux uses a GNOME shortcut for `jargon note`.

**Styles:** choose **Edit styles…** (or **Custom instructions…**) in the menu. It opens
`styles.toml` (next to the config file) with examples. Each `[table]` is a style with simple
rules (`remove_fillers`, `lowercase`, `capitalise`, `full_stop`, `bullets`, `replace`) and,
optionally, its own `hotkey`; press it to dictate in that style, and the menu shows
"Recording (email)…". A hotkey can be a gesture, such as `double ctrl+alt+j` (see
*Changing the shortcut*). `[default]` is used by the normal dictate shortcut and by new notes.
Changes apply within a couple of seconds; if the file has a mistake, the menu says what it is
and the text is left plain.

**Rewriting and translating (optional):** a style can also have an `instruction` ("Rewrite as
a short, polite email") or `translate = "fr"`. These need a model, downloaded from the menu
once and then run on your computer; nothing is sent anywhere. The whole text is rewritten or
translated at the end of the dictation, even with "Type as I pause" on, and if it fails or
takes over 30 seconds you get the text as the style's rules left it.

| Menu item | Model | Download | Speed (Apple M-series) |
|---|---|---|---|
| Download rewriter: faster | Qwen3.5 0.8B, 4-bit | 0.55 GB | about 3 s a dictation |
| Download rewriter: better | Qwen3.5 2B, 4-bit | 1.5 GB | about 7 s; follows instructions more closely |
| Download translator | versorMT-EU10 | 90 MB | under 1 s |

While a model downloads, its menu item shows the progress, and a box says when it's done.
Once downloaded, the item becomes **Remove…**, which frees the space. If both rewriters are
downloaded, styles use the better one unless you tick **Use the faster rewriter** in the menu
(greyed out until both are downloaded); a change applies from your next dictation.

The translator turns English into German, Greek, Spanish, French, Italian, Dutch, Polish,
Portuguese or Romanian. The rewriters can be told to translate, but they make mistakes that
change the meaning. On the command line: `jargon download --rewriter small` (or `large`) and
`jargon download --translator` (and `jargon download --voice` for the voice filter).

**Only your voice (optional):** Jargon can leave out anyone else speaking nearby. In the
menu's **Voice filter**, choose **Download voice filter** (29 MB), then **Learn my voice…** and
read the passage it shows, about 30 seconds, at your usual pace. From then on **Hear only my
voice** is on: before transcribing, Jargon silences each half second that doesn't sound like
you. It keeps learning from the parts of each dictation that clearly were you, so it adapts
to your other microphones and rooms; the passage always counts for at least half, so it can't
drift to someone else. Your voiceprint is 512 numbers in `voiceprint.json` in Jargon's data
folder, never audio; **Forget my voice** deletes it.

Measured on LibriSpeech's 40 test speakers (each set up from 30 s of reading), on dictations of
you, then someone else, then you again: their words in the text fell from 99% to 0.1%, and
your words wrong from 57% to 3.8%. Speaking alone, 2.2% with or without the filter. It can't
separate two people talking at once, a word right where the other voice starts or stops may be
lost, and a short reply from someone else (under a second) gets through.

The Voice filter menu shows how much of your dictation it has learned from. Learning helps most
in a new room or with background noise. A very different microphone, such as an old
phone-quality headset, can make it cut more of you (15% in a simulation); if that happens, use
**Learn my voice again…** with that microphone.

**Read aloud (optional):** select some text anywhere and press **Ctrl+Alt+R**
(**Ctrl+Option+R** on macOS); press it again to stop. Jargon reads it in a Newcastle voice,
sentence by sentence, starting within a fraction of a second. If nothing is selected it reads
the clipboard. Start dictating while it reads and it pauses, then carries on after. In the
menu's **Read aloud**, choose **Download read-aloud model** (145 MB) first, and pick the voice:
**Newcastle man** or **Newcastle woman**, and the speed: 0.75× to 2× (any speed from 0.5 to 2
in `config.toml`), at the same pitch, from your next reading. It runs on your computer, about 6 times faster than
real time on an Apple M-series Mac, with 340 MB of memory, which it frees after 10 idle minutes.

How it gets the selection: Linux reads GNOME's selection directly. macOS and Windows press
copy for you and then put your clipboard back; on macOS that needs the typing permission (as
for **Type for me**), and without it Jargon reads whatever you copied last. On the command
line: `jargon download --reader`, and `jargon read` to read or stop.

The model is Kyutai's [Pocket TTS](https://huggingface.co/kyutai/pocket-tts) (October 2026,
English), exported to ONNX for Jargon by `packaging/export-speaker.py`, which checks the
export against Kyutai's own code; it is downloaded from Jargon's GitHub release
`read-aloud-2026-10-r2`, and each file's checksum is checked. The language model is in 8 bits;
the audio decoder stays in full precision, as in 8 bits it hissed while speaking. The two voices (in
`src/jargon/voices`, 0.6 MB each) are what the model hears of two speakers from the
[VCTK](https://datashare.ed.ac.uk/handle/10283/3443) recordings, p286 and p269, made once with
Kyutai's voice copying. Jargon itself can't copy voices.

**Your own words:** choose **Edit vocabulary…** in the menu. It opens `vocabulary.txt` (in
the same folder as the config file) with examples. Put one word or name per line, and Jargon
fixes near misses after transcribing (`Kubernetis` → `Kubernetes`); or write exactly what it
hears, then `->`, then what you want (`cube cuddle -> kubectl`). Common English words are never
changed. Changes apply from your next dictation.

**Changing the shortcut:** choose **Change shortcut…** in the menu and type the one you
want, e.g. `ctrl+shift+space` (`ctrl+option+j` on macOS). It works straight away.

**Gestures:** put `double`, `triple` or `hold` in front of any shortcut, in the menu,
`config.toml` or `styles.toml`, e.g. `double ctrl+alt+j`. One key combination can then do
several things: press Ctrl+Alt+J to dictate, double-tap it for a style. A press acts at once
unless a gesture shares its keys; then Jargon waits up to 0.3 s for another tap
(`tap_seconds`), or for you to let go (a hold is 0.5 s, `hold_seconds`). Linux has no `hold`:
GNOME doesn't tell Jargon when keys are let go. On Linux, change shortcuts in Jargon, not in
GNOME's settings: Jargon rewrites its GNOME shortcuts when it starts. (Shortcuts changed in
GNOME before gestures are kept: Jargon copies them into its config once.)

### Building the apps

Each app is built on its own OS (the builds can't cross-compile):

```sh
./packaging/build-macos.sh    # on a Mac   → dist/Jargon.dmg
./packaging/build-linux.sh    # on Ubuntu  → dist/Jargon-x86_64.AppImage
./packaging/build-android.sh  # on a Mac   → dist/Jargon.apk (early test app)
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
starts a systemd user service and binds **Ctrl+Alt+J** in GNOME. To also start it at login,
run `./packaging/install-ubuntu.sh --start-at-login`; run it again without that to stop.

### NixOS (Home Manager)

```nix
# flake.nix inputs
jargon.url = "git+ssh://git@github.com/<you>/jargon";

# home-manager configuration
imports = [ inputs.jargon.homeManagerModules.default ];
services.jargon.enable = true;
services.jargon.startAtLogin = true;  # optional; otherwise `systemctl --user start jargon`
services.jargon.settings = { output = "clipboard"; };
```

The model is pinned by hash in [`nix/models.nix`](nix/models.nix); no `jargon download`
needed. Bind the shortcut yourself in *Settings → Keyboard → Custom Shortcuts* with the
command `jargon toggle` (and `jargon again` for the latest dictation again, `jargon note`
for a new note, `jargon toggle --style NAME` for a style). For gestures, bind the keys to
`jargon key ctrl+alt+j` instead, and set what each gesture does in `config.toml`.

### Windows

```powershell
git clone <this repo>; cd jargon
powershell -ExecutionPolicy Bypass -File packaging\install-windows.ps1
```

This installs Jargon with uv, downloads the model and starts it. Add `-StartAtLogin` for a
Startup-folder shortcut too; run it again without that to remove it. The hotkey is
**Ctrl+Alt+J**.

### macOS

```sh
git clone <this repo> && cd jargon
./packaging/install-macos.sh
```

This installs Jargon with uv, downloads the model and starts it. To also start it at
login, run `./packaging/install-macos.sh --start-at-login`; run it again without that to
stop. The hotkey is **Ctrl+Option+J**.

**macOS permissions:** macOS asks for **Microphone** access on the first recording, and at
startup for **Accessibility** if `output = "type"`. Click *Open System Settings* and turn on
the switch next to the entry (named `python3`, `jargon` or `Terminal`). Then restart Jargon:
`launchctl kickstart -k gui/$(id -u)/com.jargon.daemon`. Without the microphone, every
recording is silent (error tone).

If no pop-up appears, run Jargon from Terminal instead
(`launchctl bootout gui/$(id -u)/com.jargon.daemon`, then `~/.local/bin/jargon daemon`)
and grant the permissions to Terminal.

## Typing directly on Linux (optional)

GNOME doesn't let apps type into other windows. To have text typed for you, set up
[ydotool](https://github.com/ReimuNotMoe/ydotool), which works at the kernel level:

- **NixOS:** `programs.ydotool.enable = true;` and add yourself to the `ydotool` group.
- **Ubuntu:** `sudo apt install ydotool`, then run `ydotoold` with access to `/dev/uinput`.

Then turn on **Type for me** (or set `output = "type"`). ydotool assumes a US keyboard layout.

## Configuration

Optional. Create `~/.config/jargon/config.toml` (Linux, macOS) or
`%APPDATA%\jargon\config.toml` (Windows). Every key is optional:

```toml
phrase_mode = false         # type each phrase when you pause (needs output = "type")
start_at_login = false      # the click-to-run app only; ticked in its menu
threads = 4                 # CPU threads for transcription
output = "clipboard"        # "clipboard", or "type" to type at the cursor
idle_unload_minutes = 10    # free the model's RAM after this; 0 = keep it loaded
max_record_seconds = 120    # recording stops itself after this
port = 47811                # local port between `jargon toggle` and the daemon
input_device = ""           # microphone name; empty = system default
sounds = true               # start/stop/error beeps
hotkey = "ctrl+alt+j"       # Option on macOS; or a gesture, e.g. "double ctrl+alt+j"
history = false             # keep the last 10 dictations in memory, under Recent
insights = false            # count words, dictations and speaking time per day (no text)
history_hotkey = "ctrl+alt+h"  # the latest dictation again
note_hotkey = "ctrl+alt+n"     # dictate to a new note
tap_seconds = 0.3           # the longest pause between the taps of a double or triple tap
hold_seconds = 0.5          # how long a hold is (not on Linux)
notes_folder = ""                  # empty: Documents/Jargon Notes
faster_rewriter = false            # with both rewriters downloaded, use the faster one
only_my_voice = false              # silence other voices; set up from the menu first
read_hotkey = "ctrl+alt+r"         # read the selection aloud, or stop reading
read_voice = "p286"                # p286 (Newcastle man) or p269 (Newcastle woman)
read_speed = 1.0                   # 0.5 to 2: faster or slower, at the same pitch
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
- **macOS: always the error tone:** the microphone permission is missing; see the macOS
  install section above.
- **macOS: hotkey does nothing:** another app may use the same shortcut. Pick another with
  **Change shortcut…** in the menu.

## Development

```sh
uv sync                 # create .venv with all dependencies
uv run pytest           # unit tests (no microphone or model needed)
uv run ruff check .     # lint
uv run ruff format .    # format
uv run jargon daemon    # run from source
```

On NixOS, `nix develop` gives a shell with uv and PortAudio. `nix build` builds the package.

Picking up the work with a new agent? Start with [AGENTS.md](AGENTS.md).

### Code layout

| Module | Responsibility |
|---|---|
| `cli.py` | Commands; starts the daemon or the app |
| `commands.py` | The commands (toggle, again, note, read, styles) and how hotkeys reach them |
| `service.py` | The service behind the hotkeys, the menu and `jargon toggle`; the menu reads its state from here |
| `daemon.py` | State machine: idle → recording → transcribing |
| `audio.py` | Microphone capture |
| `trim.py` | Finds speech, lifts quiet stretches, finds pauses for phrase mode |
| `transcriber.py` | Loading the speech model and transcribing |
| `output.py` | Where text goes: the clipboard, or typing |
| `clipboard.py` | Copying to, reading and watching the clipboard, on each system |
| `feedback.py` | Beeps |
| `ipc.py` | Localhost protocol between `toggle` and the daemon |
| `hotkey.py` | Hotkey names and gestures, listening for them (Windows, macOS), the typing permission |
| `gestures.py` | Tells a press from a double or triple tap or a hold |
| `hotkey_macos.py` | macOS's own hotkey service |
| `config.py` | Config file and paths |
| `settings.py` | The settings every menu shows, each described once |
| `history.py` | Recent dictations, in memory only |
| `insights.py` | Counts per day (no text) and the insights page |
| `pipeline.py` | What happens to the text before it is delivered |
| `vocabulary.py` | Your own words, fixed after transcription |
| `editing.py` | Opens your files (vocabulary, styles, notes) in your editor |
| `notes.py` | Dictating to a new note |
| `styles.py` | Styles: rules for the text, each with its own hotkey |
| `rewriter.py` | The optional rewriter (Qwen3.5 on onnxruntime) |
| `translator.py` | The optional translator (versorMT-EU10 in NumPy) |
| `voice.py` | The optional voice filter: voiceprint, learning, silencing other voices |
| `speaker.py` | The optional read-aloud model (Pocket TTS on onnxruntime), sentence by sentence |
| `reader.py` | Reading aloud: playing, pausing for dictation, stopping |
| `stretch.py` | Faster or slower speech at the same pitch (WSOLA), as it streams |
| `selection.py` | The selected text (or the clipboard), for reading aloud |
| `downloads.py` | Every model Jargon can download: where from, which files, where to |
| `idle.py` | Loading a model on first use and unloading it when idle |
| `autosetup.py` | Packaged app's setup (start at login, GNOME shortcuts) |
| `menu.py` | The menu, described once: its items and what they do |
| `menubar_macos.py` | Draws it in the macOS menu bar (AppKit) |
| `tray_windows.py` | Draws it in the Windows system tray (pystray) |
| `tray_linux.py` | Draws it in the Linux top bar (D-Bus) |
| `ui.py` | The wording all three menus share, including each download's |
| `icons.py` | The microphone and the app icon all three menus share |
| `notify_linux.py` | Linux pop-ups |

`daemon.py` depends only on small interfaces, so swapping the speech model
or adding a tray icon for another desktop means adding a class, not rewriting the flow.

## License

Jargon is [GPL-3.0-or-later](LICENSE).

Model: [Parakeet TDT 0.6B v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) by NVIDIA,
licensed [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) (ONNX export by
[istupakov](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx)).

Optional rewriter: [Qwen3.5 0.8B and 2B](https://huggingface.co/Qwen) by the Qwen team,
licensed Apache 2.0 (ONNX exports by [onnx-community](https://huggingface.co/onnx-community)).

Optional translator: built with [versorMT-EU10](https://huggingface.co/software-mansion/versorMT-EU10)
by Software Mansion S.A. ([ai.swmansion.com](https://ai.swmansion.com)). Its weights are under
the [Software Mansion AI License](https://ai.swmansion.com/license/v1.0), a copy of which is
downloaded with them: free for people and organisations with under US$1M yearly revenue;
larger companies need Software Mansion's licence to use it for work. Jargon's NumPy version of
the network follows their Apache 2.0 reference code.

Optional voice filter: [WeSpeaker](https://github.com/wenet-e2e/wespeaker)'s
[CAM++ model](https://huggingface.co/Wespeaker/wespeaker-voxceleb-campplus), licensed Apache
2.0, trained on [VoxCeleb](https://www.robots.ox.ac.uk/~vgg/data/voxceleb/) (CC BY 4.0).

Optional read aloud: [Pocket TTS](https://huggingface.co/kyutai/pocket-tts) by
[Kyutai](https://kyutai.org), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/);
Jargon's ONNX export of it is under the same licence. The voices are derived from recordings of
speakers p286 and p269 in the CSTR VCTK Corpus (Yamagishi, Veaux and MacDonald, University of
Edinburgh), licensed CC BY 4.0, as enhanced by Kyutai in
[kyutai/tts-voices](https://huggingface.co/kyutai/tts-voices).

Jargon never bundles these models.
