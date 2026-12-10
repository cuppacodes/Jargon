"""Windows system-tray icon: state, last result, phrase mode and Quit (like the macOS menu bar)."""

from __future__ import annotations

from collections.abc import Callable

import pystray

from jargon.daemon import State
from jargon.hotkey import describe_windows
from jargon.settings import KEYS, LABELS, Settings
from jargon.tray_icon import COLOURS, RESULTS, STATUS, microphone


class Tray:
    def __init__(
        self,
        hotkey: str,
        on_toggle: Callable[[], None],
        settings: Settings,
    ) -> None:
        self._on_toggle = on_toggle
        self._settings = settings
        self._shortcut = describe_windows(hotkey)
        self._state = State.IDLE
        self._result = ""
        self._images = {state: microphone(colour) for state, colour in COLOURS.items()}

        item = pystray.MenuItem
        self._icon = pystray.Icon(
            "jargon",
            self._images[State.IDLE],
            "Jargon",
            menu=pystray.Menu(
                item(lambda _: self._status(), None, enabled=False),
                item(lambda _: self._toggle_label(), lambda: self._on_toggle(), default=True),
                pystray.Menu.SEPARATOR,
                *(self._setting_item(key) for key in KEYS),
                pystray.Menu.SEPARATOR,
                item("Quit Jargon", lambda: self._icon.stop()),
            ),
        )

    # Called from any thread.

    def show(self, state: State) -> None:
        self._state = state
        if state is not State.IDLE:
            self._result = ""
        self._icon.icon = self._images[state]
        self._refresh()

    def show_result(self, how: str) -> None:
        self._result = RESULTS.get(how, "")
        self._refresh()

    def run(self) -> None:
        """Show the icon and block until Quit."""

        def setup(icon: pystray.Icon) -> None:
            icon.visible = True
            icon.notify(f"Press {self._shortcut} to dictate.", "Jargon is running")

        self._icon.run(setup)

    # Internals.

    def _status(self) -> str:
        return self._result if self._state is State.IDLE and self._result else STATUS[self._state]

    def _toggle_label(self) -> str:
        verb = "Start" if self._state is State.IDLE else "Stop"
        return f"{verb} dictation ({self._shortcut})"

    def _setting_item(self, key: str) -> pystray.MenuItem:
        return pystray.MenuItem(
            LABELS[key],
            lambda: self._settings.flip(key),
            checked=lambda _: self._settings.is_on(key),
            enabled=lambda _: self._settings.is_available(key),
        )

    def _refresh(self) -> None:
        self._icon.title = f"Jargon — {self._status()}"
        self._icon.update_menu()
