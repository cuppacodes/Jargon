"""Windows system-tray icon: state, last result, phrase mode and Quit (like the macOS menu bar)."""

from __future__ import annotations

from collections.abc import Callable

import pystray

from jargon.daemon import State
from jargon.hotkey import describe_windows
from jargon.tray_icon import COLOURS, RESULTS, STATUS, microphone


class Tray:
    def __init__(
        self,
        hotkey: str,
        on_toggle: Callable[[], None],
        phrase_mode: bool,
        on_change_phrase_mode: Callable[[bool], None],
    ) -> None:
        self._on_toggle = on_toggle
        self._on_change_phrase_mode = on_change_phrase_mode
        self._phrase_mode = phrase_mode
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
                item(
                    "Type as I pause", self._toggle_phrase_mode, checked=lambda _: self._phrase_mode
                ),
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

    def _toggle_phrase_mode(self) -> None:
        self._phrase_mode = not self._phrase_mode
        self._on_change_phrase_mode(self._phrase_mode)

    def _refresh(self) -> None:
        self._icon.title = f"Jargon — {self._status()}"
        self._icon.update_menu()
