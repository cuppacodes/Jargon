"""User configuration: an optional TOML file with flat keys."""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, fields
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
IS_MACOS = sys.platform == "darwin"
IS_LINUX = not (IS_WINDOWS or IS_MACOS)


def config_dir() -> Path:
    if IS_WINDOWS:
        return Path(os.environ["APPDATA"]) / "jargon"
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "jargon"


def data_dir() -> Path:
    if IS_WINDOWS:
        return Path(os.environ["LOCALAPPDATA"]) / "jargon"
    base = os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share"
    return Path(base) / "jargon"


def models_dir() -> Path:
    """Where `jargon download` stores models. JARGON_MODELS_DIR overrides (used by Nix)."""
    override = os.environ.get("JARGON_MODELS_DIR")
    return Path(override) if override else data_dir() / "models"


def bundled_models_dir() -> Path | None:
    """Models shipped inside a packaged app (PyInstaller sets sys._MEIPASS)."""
    bundle = getattr(sys, "_MEIPASS", None)
    return Path(bundle) / "models" if bundle else None


MODEL = "parakeet-tdt-0.6b-v2"  # the speech model, fetched by `jargon download`


@dataclass(frozen=True)
class Config:
    threads: int = 4
    output: str = "clipboard"  # or "type": auto-type, off until the user turns it on
    idle_unload_minutes: int = 10
    max_record_seconds: int = 120
    port: int = 47811
    input_device: str = ""
    sounds: bool = True
    phrase_mode: bool = False  # type each phrase when you pause; needs output = "type"
    start_at_login: bool = False  # the packaged app only; ticked in its menu
    hotkey: str = "<ctrl>+<alt>+j"  # dictates; the Linux app makes GNOME shortcuts for these
    history: bool = False  # keep the last 10 dictations in memory, for the Recent menu
    insights: bool = False  # count words, dictations and seconds per day (never the text)
    faster_rewriter: bool = False  # with both rewriters downloaded, use the faster one
    only_my_voice: bool = False  # silence voices that aren't yours; needs voice.py set up
    history_hotkey: str = "<ctrl>+<alt>+h"  # delivers the latest dictation again
    note_hotkey: str = "<ctrl>+<alt>+n"  # dictates to a new note
    read_hotkey: str = "<ctrl>+<alt>+r"  # reads the selection aloud, or stops reading
    read_voice: str = "p286"  # speaker.VOICES
    read_speed: float = 1.0  # 0.5 to 2: faster or slower at the same pitch
    # Any hotkey may be a gesture: "double ctrl+alt+j", "triple …" or "hold …" (not on Linux).
    tap_seconds: float = 0.3  # the longest pause between the taps of a double or triple tap
    hold_seconds: float = 0.5  # how long a hold is
    notes_folder: str = ""  # empty: Documents/Jargon Notes

    @property
    def types(self) -> bool:
        return self.output == "type"

    @property
    def types_phrases(self) -> bool:
        return self.types and self.phrase_mode

    @property
    def model_path(self) -> Path:
        """The downloaded model if present, else the one bundled with the app."""
        downloaded = models_dir() / MODEL
        bundle = bundled_models_dir()
        bundled = bundle / MODEL if bundle else None
        if bundled and _has_files(bundled) and not _has_files(downloaded):
            return bundled
        return downloaded


def _has_files(folder: Path) -> bool:
    return folder.is_dir() and any(folder.iterdir())


OUTPUT_MODES = ("clipboard", "type")


class ConfigError(ValueError):
    pass


def load(path: Path | None = None) -> Config:
    """Load the config file if it exists; every key is optional."""
    path = path or config_dir() / "config.toml"
    if not path.exists():
        return Config()

    with path.open("rb") as f:
        raw = tomllib.load(f)

    defaults = Config()
    known = {f.name: type(getattr(defaults, f.name)) for f in fields(Config)}
    for key, value in raw.items():
        if key not in known:
            raise ConfigError(f"{path}: unknown setting '{key}'")
        if type(value) is not known[key] and not (known[key] is float and type(value) is int):
            raise ConfigError(f"{path}: '{key}' must be {known[key].__name__}")

    config = Config(**raw)
    if config.output not in OUTPUT_MODES:
        raise ConfigError(f"{path}: 'output' must be one of {', '.join(OUTPUT_MODES)}")
    from jargon.speaker import VOICES

    if config.read_voice not in VOICES:
        raise ConfigError(f"{path}: 'read_voice' must be one of {', '.join(VOICES)}")
    if not 0.5 <= config.read_speed <= 2:
        raise ConfigError(f"{path}: 'read_speed' must be from 0.5 to 2")
    return config


def save(updates: dict[str, str | int | float | bool], path: Path | None = None) -> None:
    """Change settings in the config file, keeping the others."""
    path = path or config_dir() / "config.toml"
    raw = tomllib.loads(path.read_text()) if path.exists() else {}
    raw.update(updates)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{key} = {_toml_value(value)}\n" for key, value in raw.items()))


def _toml_value(value: str | int | float | bool) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
