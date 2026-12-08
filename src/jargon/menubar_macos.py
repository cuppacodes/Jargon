"""macOS menu-bar icon: shows the state and offers Start/Stop and Quit."""

from __future__ import annotations

from collections.abc import Callable

from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSMenu,
    NSMenuItem,
    NSStatusBar,
    NSVariableStatusItemLength,
)
from Foundation import NSObject
from PyObjCTools import AppHelper

from jargon.daemon import State

ICONS = {State.IDLE: "🎙", State.RECORDING: "🔴", State.TRANSCRIBING: "⏳"}


class _Actions(NSObject):
    on_toggle: Callable[[], None] = staticmethod(lambda: None)

    def toggle_(self, _sender: object) -> None:
        type(self).on_toggle()

    def quit_(self, _sender: object) -> None:
        AppHelper.stopEventLoop()


class MenuBar:
    def __init__(self, on_toggle: Callable[[], None]) -> None:
        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyAccessory  # menu bar only, no Dock icon
        )
        _Actions.on_toggle = staticmethod(on_toggle)
        self._actions = _Actions.alloc().init()
        self._item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        self._item.button().setTitle_(ICONS[State.IDLE])

        menu = NSMenu.alloc().init()
        for title, action, key in (
            ("Start / stop dictation", "toggle:", ""),
            (None, None, None),
            ("Quit Jargon", "quit:", "q"),
        ):
            if title is None:
                menu.addItem_(NSMenuItem.separatorItem())
                continue
            entry = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, key)
            entry.setTarget_(self._actions)
            menu.addItem_(entry)
        self._item.setMenu_(menu)

    def show(self, state: State) -> None:
        """Safe to call from any thread."""
        AppHelper.callAfter(self._item.button().setTitle_, ICONS[state])

    def run(self) -> None:
        """Run the macOS event loop on the main thread until Quit."""
        AppHelper.runEventLoop()
