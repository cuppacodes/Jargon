"""Setup for the packaged app: start at login and, on GNOME, the shortcuts.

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
from dataclasses import replace
from pathlib import Path

from jargon.commands import COMMANDS
from jargon.config import IS_LINUX, IS_MACOS, IS_WINDOWS, Config, save

log = logging.getLogger(__name__)

GNOME_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
GNOME_FOLDER = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/"


def run(start_at_login: bool) -> None:
    try:
        set_start_at_login(start_at_login)
    except Exception:
        log.exception("Start at login failed; Jargon still works without it")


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


def _gsettings(*args: str) -> str:
    return subprocess.run(
        ["gsettings", *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def _set_login_linux(on: bool) -> None:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    autostart = config_home / "autostart" / "jargon.desktop"
    if not on:
        autostart.unlink(missing_ok=True)
        return
    autostart.parent.mkdir(parents=True, exist_ok=True)
    autostart.write_text(autostart_entry(launcher()))


KEY_FOLDER = "jargon-key-"  # then the key combination, e.g. jargon-key-ctrl-alt-j


def set_shortcuts(port: int, combos: list[str]) -> None:
    """One GNOME shortcut per key combination, which sends `key COMBO` to Jargon; removes
    Jargon's others (including those from before gestures: jargon, jargon-again, …)."""
    if not IS_LINUX or shutil.which("gsettings") is None:
        return  # not GNOME: the user binds `jargon toggle` themselves
    from jargon.hotkey import describe, friendly, to_gnome

    wanted = {f"{GNOME_FOLDER}{KEY_FOLDER}{friendly(c).replace('+', '-')}/": c for c in combos}
    paths = ast.literal_eval(
        _gsettings("get", GNOME_SCHEMA, "custom-keybindings").removeprefix("@as ").strip()
    )
    ours = [p for p in paths if p.startswith(f"{GNOME_FOLDER}jargon")]
    for path in ours:
        if path not in wanted:
            _gsettings("reset-recursively", f"{GNOME_SCHEMA}.custom-keybinding:{path}")
    new = [p for p in paths if p not in ours or p in wanted]
    new += [p for p in wanted if p not in new]
    if new != paths:
        _gsettings("set", GNOME_SCHEMA, "custom-keybindings", str(new))
    for path, combo in wanted.items():
        schema = f"{GNOME_SCHEMA}.custom-keybinding:{path}"
        _gsettings("set", schema, "name", f"Jargon: {describe(combo)}")
        _gsettings("set", schema, "command", toggle_command(port, f"key {friendly(combo)}"))
        _gsettings("set", schema, "binding", to_gnome(combo))


def import_gnome_shortcuts(config: Config) -> Config:
    """Jargon's shortcuts used to be GNOME's, changed in its settings. Those changed there are
    saved in Jargon's config, once: set_shortcuts then replaces the old shortcuts."""
    if not IS_LINUX or shutil.which("gsettings") is None:
        return config
    from jargon.hotkey import from_gnome, parse

    found: dict[str, str] = {}
    for command in COMMANDS:
        if not command.gnome_folder:  # newer than GNOME's shortcuts
            continue
        schema = f"{GNOME_SCHEMA}.custom-keybinding:{GNOME_FOLDER}{command.gnome_folder}/"
        try:
            hotkey = from_gnome(_gsettings("get", schema, "binding").strip("'"))
        except (OSError, subprocess.CalledProcessError, ValueError):
            continue
        if hotkey and hotkey != parse(getattr(Config(), command.setting)):
            found[command.setting] = hotkey
    if found:
        log.info("Keeping the shortcuts changed in GNOME's settings: %s", found)
        save(found)
        config = replace(config, **found)
    return config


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
