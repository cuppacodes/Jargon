"""First-launch setup for the packaged app: start at login and, on GNOME, the shortcut.

Every step is idempotent and runs on each launch, so moving the app repairs itself.
"""

from __future__ import annotations

import ast
import contextlib
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from jargon.config import IS_LINUX, IS_MACOS, IS_WINDOWS

log = logging.getLogger(__name__)

GNOME_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
GNOME_FOLDER = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"
GNOME_PATH = f"{GNOME_FOLDER}jargon/"
GNOME_KEY = f"{GNOME_SCHEMA}.custom-keybinding:{GNOME_PATH}"
GNOME_BINDING = "<Control><Alt>j"
# Jargon's GNOME shortcuts: folder, name, the command it sends, the default keys.
GNOME_SHORTCUTS = [
    ("jargon", "Jargon dictation", "toggle", GNOME_BINDING),
    ("jargon-again", "Jargon: the latest dictation again", "again", "<Control><Alt>h"),
    ("jargon-note", "Jargon: dictate to a new note", "note", "<Control><Alt>n"),
]


def run(port: int, start_at_login: bool) -> None:
    steps = [lambda: set_start_at_login(start_at_login)]
    if IS_LINUX:
        steps.append(lambda: _setup_gnome_shortcut(port))
    for step in steps:
        try:
            step()
        except Exception:
            log.exception("First-launch setup failed; Jargon still works without it")


def set_start_at_login(on: bool) -> None:
    """Raises if the system refuses."""
    if IS_LINUX:
        _set_login_linux(on)
    elif getattr(sys, "frozen", False):  # only the packaged app can register itself
        if IS_MACOS:
            _set_login_macos(on)
        elif IS_WINDOWS:
            _set_login_windows(on)


# Linux


def launcher() -> str:
    """The command that starts this app: the AppImage, or the frozen executable."""
    return os.environ.get("APPIMAGE") or sys.executable


def autostart_entry(command: str) -> str:
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Jargon\n"
        "Comment=Offline voice dictation\n"
        f'Exec="{command}"\n'
        "X-GNOME-Autostart-enabled=true\n"
    )


def toggle_command(port: int, command: str = "toggle") -> str:
    """Send a command by writing to the daemon's port directly: instant, needs only bash."""
    return f"bash -c 'echo {command} > /dev/tcp/127.0.0.1/{port}'"


def with_binding(current: str, path: str) -> str | None:
    """Add `path` to a gsettings string list; None if it is already there."""
    paths = ast.literal_eval(current.removeprefix("@as ").strip())
    return None if path in paths else str([*paths, path])


def _gsettings(*args: str) -> str:
    return subprocess.run(
        ["gsettings", *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def gnome_shortcut() -> str:
    """The shortcut GNOME has for Jargon, e.g. '<ctrl>+<alt>+j'; empty if there is none."""
    from jargon.hotkey import from_gnome

    try:
        return from_gnome(_gsettings("get", GNOME_KEY, "binding").strip("'"))
    except (OSError, subprocess.CalledProcessError, ValueError):
        return ""  # not GNOME, or a key Jargon can't name


def set_gnome_shortcut(hotkey: str) -> None:
    """Change Jargon's GNOME shortcut, as Settings > Keyboard would."""
    from jargon.hotkey import to_gnome

    _gsettings("set", GNOME_KEY, "binding", to_gnome(hotkey))


def _set_login_linux(on: bool) -> None:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    autostart = config_home / "autostart" / "jargon.desktop"
    if not on:
        autostart.unlink(missing_ok=True)
        return
    autostart.parent.mkdir(parents=True, exist_ok=True)
    autostart.write_text(autostart_entry(launcher()))


STYLE_FOLDER = "jargon-style-"


def set_style_shortcuts(port: int, hotkeys: dict[str, str]) -> None:
    """One GNOME shortcut per style (hotkey -> style name); removes those of styles now gone."""
    if not IS_LINUX or shutil.which("gsettings") is None:
        return
    from jargon.hotkey import to_gnome

    wanted = {f"{GNOME_FOLDER}{STYLE_FOLDER}{name}/": (name, key) for key, name in hotkeys.items()}
    paths = ast.literal_eval(
        _gsettings("get", GNOME_SCHEMA, "custom-keybindings").removeprefix("@as ").strip()
    )
    for path in paths:
        if STYLE_FOLDER in path and path not in wanted:
            _gsettings("reset-recursively", f"{GNOME_SCHEMA}.custom-keybinding:{path}")
    kept = [p for p in paths if STYLE_FOLDER not in p or p in wanted]
    new = kept + [p for p in wanted if p not in kept]
    if new != paths:
        _gsettings("set", GNOME_SCHEMA, "custom-keybindings", str(new))
    for path, (name, key) in wanted.items():
        schema = f"{GNOME_SCHEMA}.custom-keybinding:{path}"
        _gsettings("set", schema, "name", f"Jargon: dictate in the {name} style")
        _gsettings("set", schema, "command", toggle_command(port, f"style {name}"))
        _gsettings("set", schema, "binding", to_gnome(key))


def _setup_gnome_shortcut(port: int) -> None:
    if shutil.which("gsettings") is None:
        return  # not GNOME: the user binds `jargon toggle` themselves

    for folder, name, command, binding in GNOME_SHORTCUTS:
        path = f"{GNOME_FOLDER}{folder}/"
        key = f"{GNOME_SCHEMA}.custom-keybinding:{path}"
        updated = with_binding(_gsettings("get", GNOME_SCHEMA, "custom-keybindings"), path)
        if updated:
            _gsettings("set", GNOME_SCHEMA, "custom-keybindings", updated)
        _gsettings("set", key, "name", name)
        _gsettings("set", key, "command", toggle_command(port, command))
        if _gsettings("get", key, "binding") in ("''", ""):  # keep a shortcut the user changed
            _gsettings("set", key, "binding", binding)


# macOS


def _set_login_macos(on: bool) -> None:
    """Add or remove the login item (System Settings > General > Login Items)."""
    from ServiceManagement import SMAppService

    service = SMAppService.mainAppService()
    enabled, needs_approval = 1, 2  # SMAppServiceStatus
    status = service.status()
    if on and status != enabled:
        ok, error = service.registerAndReturnError_(None)
    elif not on and status in (enabled, needs_approval):
        ok, error = service.unregisterAndReturnError_(None)
    else:
        return
    if not ok:
        raise OSError(f"macOS refused to change Login Items: {error}")


# Windows


def _set_login_windows(on: bool) -> None:
    """Add or remove the entry the installer also writes (and the uninstaller removes)."""
    import winreg

    path = r"Software\Microsoft\Windows\CurrentVersion\Run"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as key:
        if on:
            winreg.SetValueEx(key, "Jargon", 0, winreg.REG_SZ, f'"{sys.executable}"')
        else:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteValue(key, "Jargon")
