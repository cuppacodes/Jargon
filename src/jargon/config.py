"""User configuration: an optional TOML file with flat keys."""

from __future__ import annotations

import os
import sys
import tomllib
from dataclasses import dataclass, field, fields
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


PARAKEET_MODEL = "parakeet-tdt-0.6b-v2"


@dataclass(frozen=True)
class Config:
    engine: str = "parakeet"  # or "whisper"
    model: str = "distil-small.en"  # whisper only
    threads: int = 4
    output: str = field(default_factory=lambda: "clipboard" if IS_LINUX else "type")
    idle_unload_minutes: int = 10
    max_record_seconds: int = 120
    port: int = 47811
    input_device: str = ""
    sounds: bool = True
    phrase_mode: bool = False  # transcribe and output each phrase when you pause
    hotkey: str = "<ctrl>+<alt>+j"  # Windows/macOS; on Linux bind `jargon toggle` in GNOME.

    @property
    def model_name(self) -> str:
        return PARAKEET_MODEL if self.engine == "parakeet" else self.model

    @property
    def model_path(self) -> Path:
        """The downloaded model if present, else the one bundled with the app."""
        downloaded = models_dir() / self.model_name
        bundle = bundled_models_dir()
        bundled = bundle / self.model_name if bundle else None
        if bundled and _has_files(bundled) and not _has_files(downloaded):
            return bundled
        return downloaded


def _has_files(folder: Path) -> bool:
    return folder.is_dir() and any(folder.iterdir())


OUTPUT_MODES = ("clipboard", "type")
ENGINES = ("parakeet", "whisper")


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
        if type(value) is not known[key]:
            raise ConfigError(f"{path}: '{key}' must be {known[key].__name__}")

    config = Config(**raw)
    if config.engine not in ENGINES:
        raise ConfigError(f"{path}: 'engine' must be one of {', '.join(ENGINES)}")
    if config.output not in OUTPUT_MODES:
        raise ConfigError(f"{path}: 'output' must be one of {', '.join(OUTPUT_MODES)}")
    return config


def save(updates: dict[str, str | int | bool], path: Path | None = None) -> None:
    """Change settings in the config file, keeping the others."""
    path = path or config_dir() / "config.toml"
    raw = tomllib.loads(path.read_text()) if path.exists() else {}
    raw.update(updates)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"{key} = {_toml_value(value)}\n" for key, value in raw.items()))


def _toml_value(value: str | int | bool) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
