"""First-launch setup for the packaged app: start at login and, on GNOME, the shortcut.

Every step is idempotent and runs on each launch, so moving the app repairs itself.
"""

from __future__ import annotations

import ast
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from jargon.config import IS_LINUX, IS_MACOS

log = logging.getLogger(__name__)

GNOME_SCHEMA = "org.gnome.settings-daemon.plugins.media-keys"
GNOME_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/jargon/"
GNOME_KEY = f"{GNOME_SCHEMA}.custom-keybinding:{GNOME_PATH}"
GNOME_BINDING = "<Control><Alt>j"


def run(port: int) -> None:
    try:
        if IS_LINUX:
            _setup_linux(port)
        elif IS_MACOS:
            _setup_macos()
    except Exception:
        log.exception("First-launch setup failed; Jargon still works without it")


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


def toggle_command(port: int) -> str:
    """Toggle by writing to the daemon's port directly: instant, needs only bash."""
    return f"bash -c 'echo toggle > /dev/tcp/127.0.0.1/{port}'"


def with_binding(current: str, path: str) -> str | None:
    """Add `path` to a gsettings string list; None if it is already there."""
    paths = ast.literal_eval(current.removeprefix("@as ").strip())
    return None if path in paths else str([*paths, path])


def _gsettings(*args: str) -> str:
    return subprocess.run(
        ["gsettings", *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def gnome_shortcut() -> str:
    """The shortcut GNOME has for Jargon, e.g. '<Control><Alt>j'; empty if there is none."""
    try:
        return _gsettings("get", GNOME_KEY, "binding").strip("'")
    except (OSError, subprocess.CalledProcessError):
        return ""  # not GNOME


def _setup_linux(port: int) -> None:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    autostart = config_home / "autostart" / "jargon.desktop"
    autostart.parent.mkdir(parents=True, exist_ok=True)
    autostart.write_text(autostart_entry(launcher()))

    if shutil.which("gsettings") is None:
        return  # not GNOME: the user binds `jargon toggle` themselves

    updated = with_binding(_gsettings("get", GNOME_SCHEMA, "custom-keybindings"), GNOME_PATH)
    if updated:
        _gsettings("set", GNOME_SCHEMA, "custom-keybindings", updated)
    _gsettings("set", GNOME_KEY, "name", "Jargon dictation")
    _gsettings("set", GNOME_KEY, "command", toggle_command(port))
    if _gsettings("get", GNOME_KEY, "binding") in ("''", ""):  # keep a shortcut the user changed
        _gsettings("set", GNOME_KEY, "binding", GNOME_BINDING)


# macOS


def _setup_macos() -> None:
    """Register as a login item (System Settings > General > Login Items)."""
    if not getattr(sys, "frozen", False):
        return  # only the packaged Jargon.app can register itself
    from ServiceManagement import SMAppService

    service = SMAppService.mainAppService()
    if service.status() != 1:  # SMAppServiceStatusEnabled
        ok, error = service.registerAndReturnError_(None)
        if not ok:
            log.warning("Could not add Jargon to Login Items: %s", error)
