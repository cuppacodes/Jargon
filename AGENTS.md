# Working on Jargon: notes for coding agents

Last updated 11 December 2026. Read this first, then [README.md](README.md) for how
the app works.

## What Jargon is

Offline voice dictation for macOS, Linux (GNOME on Wayland: Ubuntu and NixOS) and
Windows. Press a hotkey, speak, press again; the text is put on the clipboard (or typed
at the cursor, if the user turns that on). The speech model is NVIDIA Parakeet TDT 0.6B
v2, int8 ONNX via onnx-asr, running on the CPU. Python 3.13 managed by uv, GPL-3.0-or-later.

## Status per platform

| Platform | Click-to-run app | Status |
|---|---|---|
| macOS | `packaging/build-macos.sh` → `dist/Jargon.dmg` (menu-bar app) | **Working** on macOS 27.3, including Parakeet. A shortcut that toggled repeatedly and a crash while typing are fixed in code (see below) but not yet confirmed in daily use. Read aloud plays and pauses correctly when driven from code; not yet tried with the real hotkey. |
| Linux | `packaging/build-linux.sh` → `dist/Jargon-<arch>.AppImage` (top-bar icon) | **Working** on ARM (aarch64) in an Ubuntu 26.04 VM. Checked there: icon, pop-ups, dictation to the clipboard through a virtual microphone, the three menu settings (clicked over D-Bus), and read aloud (selection read through the GNOME shortcut, voice chosen from the menu). The Intel/AMD (x86_64) AppImage has **not been built**. |
| Windows | `packaging/build-windows.ps1` → `dist/Jargon-Setup.exe` (tray app, Inno Setup) | **Written but never run on Windows.** Expect a fix or two on first build. |
| Android | `packaging/build-android.sh` → `dist/Jargon.apk` | **Early test app** (`android/`, Kotlin): record, transcribe, copy, and show speed and memory. Works in the emulator; not tried on a phone. No keyboard yet. |
| NixOS | `nix build`, Home Manager module `services.jargon` | Package builds and transcribes; the Home Manager module is untested on a real system. Not rebuilt since `dbus-fast` and `pillow` were added for the Linux icon. |

Tests: `uv run pytest` (Linux and macOS each skip the other's icon or hotkey tests), `uv run ruff check .`, `uv run ruff format .`.

## Settled decisions

- **Parakeet only.** Whisper was removed on purpose (Parakeet: 2.4% word errors versus
  6.4%, about 2.5× faster).
- **Android, not iOS.** iOS keyboards can't use the microphone and sharing needs a paid
  account. On Android, keep memory low to support more phones: it uses Parakeet TDT 110M
  (4.5% word errors and about 700 MB peak, versus 3.0% and 1,780 MB for 0.6B on the same 73
  LibriSpeech clips on a Mac).
- **Toggle mode.** Hotkey press to start and press to stop. Sounds for feedback, plus an
  icon with a menu on all three systems.
- **Typing is opt-in.** Every system starts with the clipboard; "Type for me" in the
  menu turns typing on (`output = "type"`). macOS only asks for the typing permission then.
  Linux needs ydotool. If typing isn't possible, text is copied instead.
- **Phrase mode is optional and needs typing.** It's off by default (`phrase_mode`). The menu
  item "Type as I pause (may be less accurate)" is greyed out, and has no effect, unless "Type
  for me" is on. Keep the warning.
- **Start at login is opt-in, everywhere.** The app's setting (`start_at_login`) is off until
  ticked, and it applies it on every launch, so it also repairs itself when the app is moved
  (and removes a login entry left from when it was on by default). The Windows installer
  writes no Run value; it only removes the app's on uninstall. The command-line installers
  start the daemon now, and at login only with `--start-at-login` (`-StartAtLogin` on
  Windows, `services.jargon.startAtLogin` on NixOS); run again without it to undo.
- **Runtime model.** A daemon on TCP 127.0.0.1:47811. The model unloads after 10 idle
  minutes and recordings are capped at 2 minutes. No network access at runtime; only
  `jargon download` fetches.
- **Rewriting and translating are optional downloads, never bundled.** Chosen by measuring
  ten dictations on a Mac. Rewriter: Qwen3.5 (Apache 2.0) on onnxruntime, two sizes, 0.8B
  (0.55 GB, 2–5 s) and 2B (1.5 GB, 5–13 s, made nothing up); neither translates reliably (the
  0.8B once reversed a sentence's meaning). Translator: versorMT-EU10 (45M parameters,
  under 1 s), reimplemented in NumPy from its reference code and checked to give the same
  translations; its weights are free under US$1M revenue only, so the menu says so before
  downloading and the README credits Software Mansion. Ruled out: Gemma 3 (Google's own
  terms), Gemma 4 E2B (2.3–3.6 GB), Liquid AI's LFM (revenue licence), llama-cpp-python (no
  wheels). The runtime is still offline; only the download items and `jargon download` fetch.
- **Each rewriter size has its own prompt.** Measured with eight instructions on a short and
  a long dictation: the 2B follows two worked examples (`rewriter.EXAMPLES`) best and then
  wrote every form asked for; told "if the instruction does not fit, fix the grammar" it
  often did only that (no email). The 0.8B did worse with the examples, so it gets the rules
  alone; it still sometimes adds small things ("grab a coffee"). The fixed opening (rules and
  examples) is read once when the model loads and each rewrite starts from that state: same
  words, about half the time. "[Your Name]"-style placeholders are removed in `clean`.
- **The small rewriter sometimes refuses** ("I cannot fulfill this request") when the text
  doesn't suit the instruction. The system prompt forbids it, and `rewriter.clean` treats a
  reply that still starts like that as a failure, so the text arrives as the rules left it,
  with the error sound. It also strips "Here is the rewritten text:" openings.
- **The voice filter is optional, and learns.** WeSpeaker CAM++ (29 MB, `voice.py`) judges
  1.5 s windows every 0.5 s against a voiceprint and silences what's below 0.35 (cosine), after
  `prepare()` and before Parakeet (`Plan.hear`). Set up by reading `ui.PASSAGE` (written for
  Jargon); learns only from windows at 0.6 or above, and the reading always weighs at least
  half. Measured on LibriSpeech test-clean (cut-off, margins and learning): see the README. A
  margin around kept speech made it worse. Its Kaldi filterbank is NumPy, checked against
  kaldi-native-fbank. Two voices at once can't be separated. Separate voiceprints were tried
  and dropped: learned automatically, they let in 4–14% of others' windows (one blend: 2–3%);
  a second reading on a phone-quality headset kept far more of you but let in 13% of others,
  as such audio makes voices alike to the model. On that headset one print cuts 15% of you.
- **Read aloud is optional, with two voices.** Kyutai's Pocket TTS (CC BY 4.0, English,
  October 2026), chosen by ear over Kokoro (its espeak accents weren't heard as accents) and
  Piper. Exported by `packaging/export-speaker.py` (the export matches Kyutai's own generation
  to 0.0003 with the same noise); the files are in the GitHub release
  `read-aloud-2026-10-r2`, pinned by SHA-256 in `downloads.READER`. The step model is int8;
  the decoder is full precision (+25 MB), because the int8 one hissed while speaking (its error
  was 17 dB below the speech, chosen by ear); r1 had the int8 decoder. The export of the April model
  sounded worse. Voices: VCTK p286 and p269 (Newcastle), only those for now; each is the
  model's input for its recording (`src/jargon/voices/*.npy`), made with Kyutai's voice copying,
  which is gated behind their terms, so Jargon ships no voice copying. A new model version means
  running the script again (it makes the voices too) and a new release.
- **Reading speed is stretched afterwards.** Pocket TTS has no speed control, so `stretch.py`
  (WSOLA: 30 ms windows, nudged up to 7.5 ms to line up) changes the speed at the same pitch
  as the audio streams. Checked on read-aloud speech: exact lengths at 0.75–2×, and Parakeet
  heard every word even at 2×. The menu offers 0.75, 1, 1.25, 1.5 and 2; it applies from the
  next reading.
- **Reading pauses for dictation.** `Service.plan_for` pauses it before the microphone opens,
  since opening it restarts PortAudio on macOS and Windows (`audio.rescan`); it resumes when the
  dictation is over, or at once if it couldn't start. The selection: GNOME's primary selection
  on Linux; Cmd+C (with the typing permission) or Ctrl+C elsewhere, then the clipboard is put
  back; else the clipboard.
- **Unsigned builds, no paid developer accounts.** Each app is built on its own OS.
- **No CI.** No GitHub Actions; everything runs locally.
- **GitHub releases.** Files too big for the repo go in releases on cuppacodes/Jargon, pinned
  by SHA-256 in `downloads.py`, never changed once published (a new model gets a new tag).
  Published: `read-aloud-2026-10` (first read-aloud model, int8 decoder; its tag points at the
  commit before the export script) and `read-aloud-2026-10-r2` (the one Jargon uses). The apps are released as `v0.1.0` (`Jargon.dmg`,
  `Jargon-aarch64.AppImage`) only after they have been tested by hand; that release is not
  out yet. The release needs no Windows or x86_64 Linux file until those can be built.
- **Keep code simple and clean.**
- **Conventional Commits.** Every commit is `type(scope): summary`.

## Things learned the hard way

- **macOS 27.3 permissions.**
  - The Accessibility list only accepts Apple-designated assistive apps.
  - Typing permission now lives under **System & App Protection Override**.
  - Unsigned rebuilds may need the permission removed and re-added.
- **macOS hotkeys.** Don't watch the keyboard with pynput: if Ctrl is released before J, Option
  turns the J release into "∆", J looks stuck and Ctrl+Option alone toggles. `hotkey_macos.py`
  uses the system hotkey service, which also needs no permission and reports releases too.
  Windows still uses pynput (its own matching, for releases).
- **Gestures are on key combinations only.** Any hotkey may start with double, triple or hold
  (`gestures.py`). Lone modifiers (double-tap Ctrl) were ruled out: they need every key
  watched (a new macOS permission, root-like access on Linux). A press waits only when a
  gesture shares its keys. Linux has no hold: GNOME shortcuts send a press, never a release.
- **Linux shortcuts are Jargon's.** One GNOME shortcut per key combination sends `key COMBO`
  (spelled without < >, which the shell would read); the config, not GNOME, is the truth, and
  GNOME entries are rewritten at launch. Shortcuts changed in GNOME before this were copied into
  the config once (`import_gnome_shortcuts`).
- **History stays in memory.** "Keep recent dictations" is off by default and keeps 10 in a
  deque, never on disk. Choosing one from Recent copies it; the history hotkey (and `jargon
  again`) delivers the latest through the current output.
- **Insights are numbers only.** Off until "Keep insights" is ticked. Each day keeps words spoken
  (counted before any rewriting), dictations and seconds recorded, in `insights.json` in the data
  folder; never the text. "Show insights…" writes a static HTML page next to it and opens it in
  the browser (`editing.show`). Words per minute includes pauses; time saved is against 40 wpm.
- **Vocabulary is fixed after transcription.** Parakeet's decoding is untouched. Pairs are
  exact; listed words also catch near misses, but only when spelling (difflib ≥ 0.85, or 0.8
  if the sound is very close) and the consonant skeleton both match, never for common English
  words, and a two-word run only when it fits better than either word alone. It changed none
  of 73 ordinary sentences with a 40-word tech list. Files are reread when a recording starts.
- **Notes are files.** A note dictation (`Job(note=True)`, fixed when the recording
  starts) is written once to a dated `.md` in Documents/Jargon Notes and opened with the
  default editor, on all three systems (no Apple Notes, so no new macOS permission). It
  ignores phrase mode and goes into history like any other dictation.
- **Styles are rules in styles.toml.** `[default]` is Custom Instructions (the dictate hotkey
  and notes). Rules run in a fixed order: replace, fillers, lowercase, capitalise, full stop,
  bullets. The file is reread for each recording; a watcher thread reloads its hotkeys every
  2 s (on macOS they are registered on the main thread). Any mistake, including a hotkey
  clash, makes every style plain and shows the reason in the menu. Names are short because
  `jargon toggle --style NAME` sends `style NAME` over the 64-byte IPC line.
- **Same app everywhere.** The menu is described once, in `menu.py` (items, what they do,
  the "Change shortcut…" flow), with wording and icons in `ui.py`. Each system only draws it
  and shows its own boxes (an alert on macOS, zenity on Linux, tkinter on Windows). Only macOS
  has "Permissions…" (`asks_permission`). A test reads all three screens' source to check they
  have every method a `Screen` needs, so Windows is checked too.
- **Tests never download.** `tests/conftest.py` makes `snapshot_download` fail. A test once
  fetched the real translator because the menu's list of models held the function the test
  had replaced. Tests that download replace `snapshot_download` itself (see `fake_hub`).
- **One description per model.** `downloads.py` lists every model (speech, both rewriters,
  translator) with its repo, revision and files; `jargon download`, the menu and "installed?"
  all read it. `nix/models.nix` pins the speech model separately: keep the revisions the same.
- **macOS keyboard layout.** Reading it off the main thread crashes the app now and then
  (`dispatch_assert_queue_fail`). pynput's `Controller()` reads it, so `make_output` creates it
  early, on the main thread.
- **Microphones that appear later.** PortAudio lists devices once, at start-up, so AirPods
  connected afterwards gave "Nothing heard" and then error -9986. `audio.rescan()` re-reads
  them before each recording on macOS and Windows (3 ms); Linux doesn't need it (and it takes
  250 ms there).
- **Tests never touch real folders.** `tests/conftest.py` points config, data and models at a
  temporary folder; a test of "Remove…" once deleted a real downloaded model.
- **Python version.** onnxruntime has no wheels for Python 3.15; `.python-version` pins
  3.13.
- **NixOS onnxruntime.** The nixpkgs build enables OpenVINO, which crashes on this model,
  so `transcriber.py` forces `CPUExecutionProvider`.
- **PyInstaller paths.** The spec's `workpath` is `<--workpath>/jargon`, and relative
  paths resolve from the repo root.
- **Windowed Windows app has no console.** `sys.stdout`/`sys.stderr` are `None` there, and
  huggingface_hub's progress bar crashed every download ("check the internet connection").
  `_setup_logging` points them at `os.devnull`.
- **Typing on Windows waits for the modifiers.** The hotkey's Ctrl+Alt are often still held
  when the text is ready, and Windows adds held keys to every typed letter (shortcuts fired
  all over). `output._modifiers_let_go` waits up to 3 s, else the text is copied instead.
  macOS doesn't need it: pynput sets each event's modifier flags itself.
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

- **Distance from the mic.** Don't cut silence off the ends: a voice that fades as you move
  away looks like silence, and cutting lost whole endings (about 45% word errors on a quiet mic,
  versus 6% now). `trim.py` keeps everything, lifts stretches more than 6 dB below the loudest,
  and carries a piece too faint to be sure of into the next one. Lifting all speech, or giving
  the model under a second of noise, made it worse (it hears "Okay." in noise). Android's
  `Audio.kt` does the same.
- **Android memory.** The model's memory grows with the length of its input, so `split()` cuts
  recordings into pieces of at most 20 s. The model is stored uncompressed in the APK: it loads
  in about 1.5 s instead of 5 s.

## Open items and ideas

1. **Windows first run.** Build with `build-windows.ps1`, install, and test the tray,
   hotkey, all three menu settings (start at login writes the same `Run` registry value as
   the installer) and the uninstaller. Fix whatever breaks.
2. **Linux on real hardware.** Build the x86_64 AppImage on an Intel/AMD Ubuntu machine. Not
   yet tried by hand on any Linux: opening the menu with the mouse, "Change shortcut…",
   pressing Ctrl+Alt+J, a real microphone, and typing with ydotool.
3. **NixOS.** Run `nix build` again and try the Home Manager module on a real system.
4. **Android.** Measure speed and memory on a real phone, then add a keyboard with a mic button
   that types into any app. Release builds are signed with the local debug key for now.
5. **Rewriter, translator and read aloud on Windows.** Check the download items (tkinter
   boxes), the speed of both rewriter sizes on an ordinary PC, and reading the selection
   (Ctrl+C with the hotkey's keys let go first; untested).
6. **First app release.** Once `Jargon.dmg` and `Jargon-aarch64.AppImage` (built 11 December)
   are tested by hand, publish them as `v0.1.0`, with notes drawn from the README (how to
   open an unsigned app, what's missing: Windows and x86_64 Linux).
7. **Phrase pause length.** It's 0.7 s (`PHRASE_PAUSE_SECONDS` in `trim.py`). It
   could be longer or configurable.
