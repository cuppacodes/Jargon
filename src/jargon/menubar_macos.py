"""The macOS menu-bar icon: draws the shared menu (menu.py) with AppKit."""

from __future__ import annotations

import io
from collections.abc import Callable

from AppKit import (
    NSAlert,
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSImage,
    NSMakeRect,
    NSMakeSize,
    NSMenu,
    NSMenuItem,
    NSStatusBar,
    NSTextField,
    NSVariableStatusItemLength,
    NSWorkspace,
)
from Foundation import NSURL, NSData, NSObject
from PyObjCTools import AppHelper

from jargon import icons, ui
from jargon.daemon import State
from jargon.hotkey import may_type, typing_permission
from jargon.menu import Item, Menu

SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security"
PANES = {"Accessibility": "?Privacy_Accessibility"}
OK = 1000  # NSAlertFirstButtonReturn


class _Actions(NSObject):
    """Receives menu clicks (AppKit needs an Objective-C object as the target)."""

    menubar: MenuBar | None = None

    def choose_(self, sender: object) -> None:
        type(self).menubar.choose(sender.tag())


class MenuBar:
    """Draws the menu (menu.Menu) in the menu bar. Items run on the main thread, which the
    boxes they may open need."""

    asks_permission = True

    def __init__(self, menu: Menu) -> None:
        self._menu = menu
        self._runs: list[Callable[[], None]] = []  # by the tag of their menu item
        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyAccessory  # menu bar only, no Dock icon
        )
        _Actions.menubar = self
        self._actions = _Actions.alloc().init()
        self._item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        self._icons = {state: _menu_bar_image(state) for state in State}
        self._ns_menu = NSMenu.alloc().init()
        self._ns_menu.setAutoenablesItems_(False)
        self._item.setMenu_(self._ns_menu)

    # Called from any thread.

    def redraw(self) -> None:
        AppHelper.callAfter(self._draw)

    def post(self, job: Callable[..., None], *args: object) -> None:
        """Hotkeys are registered with the system on the main thread."""
        AppHelper.callAfter(job, *args)

    def inform(self, title: str, text: str) -> None:
        AppHelper.callAfter(_alert, title, text, ["OK"])

    def run(self) -> None:
        """Run the macOS event loop on the main thread until Quit."""
        self._draw()
        AppHelper.callAfter(self.explain_typing, False)
        AppHelper.runEventLoop()

    # Main thread only.

    def quit(self) -> None:
        AppHelper.stopEventLoop()

    def choose(self, tag: int) -> None:
        if 0 <= tag < len(self._runs):
            self._runs[tag]()

    def confirm(self, title: str, text: str, yes: str) -> bool:
        return _alert(title, text, [yes, ui.CANCEL]) == OK

    def ask(self, title: str, text: str, value: str) -> str | None:
        field = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 240, 24))
        field.setStringValue_(value)
        if _alert(title, text, [ui.SAVE, ui.CANCEL], accessory=field) != OK:
            return None
        return field.stringValue()

    def tell(self, title: str, text: str) -> None:
        _alert(title, text, ["OK"])

    def explain_typing(self, always: bool) -> None:
        if not self._menu.view().typing or may_type():
            if always:
                _alert("All set", "Jargon has the permissions it needs.", ["OK"])
            return
        name = typing_permission()
        answer = _alert(
            "Jargon needs permission to type",
            f"Until then, text goes to the clipboard.\n\nUnder {name}, click +, choose Jargon from "
            "Applications and turn it on. Then quit Jargon from this menu and open it again.",
            ["Open Settings", "Later"],
        )
        if answer == OK:  # a list without a known link opens Privacy & Security
            url = NSURL.URLWithString_(SETTINGS_URL + PANES.get(name, ""))
            NSWorkspace.sharedWorkspace().openURL_(url)

    def _draw(self) -> None:
        view = self._menu.view()
        self._item.button().setImage_(self._icons[view.state])
        self._runs = []
        self._fill(self._ns_menu, view.items)

    def _fill(self, ns_menu: NSMenu, items: tuple[Item, ...]) -> None:
        ns_menu.removeAllItems()
        for item in items:
            if item.line:
                ns_menu.addItem_(NSMenuItem.separatorItem())
                continue
            entry = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
                item.label, "choose:" if item.run else None, item.key
            )
            entry.setTarget_(self._actions)
            entry.setEnabled_(item.enabled)
            if item.checked is not None:
                entry.setState_(int(item.checked))
            if item.run:
                entry.setTag_(len(self._runs))
                self._runs.append(item.run)
            if item.children is not None:
                submenu = NSMenu.alloc().init()
                submenu.setAutoenablesItems_(False)
                self._fill(submenu, item.children)
                entry.setSubmenu_(submenu)
            ns_menu.addItem_(entry)


def _alert(title: str, text: str, buttons: list[str], accessory: object = None) -> int:
    NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    alert = NSAlert.alloc().init()
    alert.setMessageText_(title)
    alert.setInformativeText_(text)
    for button in buttons:
        alert.addButtonWithTitle_(button)
    if accessory is not None:
        alert.setAccessoryView_(accessory)
    return alert.runModal()


def _menu_bar_image(state: State) -> NSImage:
    """The same microphone as on Windows and Linux. Idle is a template: macOS tints it."""
    template = state is State.IDLE
    png = io.BytesIO()
    icons.microphone("#000000" if template else icons.COLOURS[state], 36).save(png, "PNG")
    data = png.getvalue()
    image = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(data, len(data)))
    image.setSize_(NSMakeSize(18, 18))
    image.setTemplate_(template)
    return image
