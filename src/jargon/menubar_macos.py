"""macOS menu-bar icon: state, last result, settings, shortcut, permissions and Quit."""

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

from jargon import ui
from jargon.daemon import State
from jargon.hotkey import describe, friendly, may_type, parse, typing_permission
from jargon.settings import AUTO_TYPE, KEYS, LABELS, Settings

SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security"
PANES = {"Accessibility": "?Privacy_Accessibility"}
OK = 1000  # NSAlertFirstButtonReturn


class _Actions(NSObject):
    """Receives menu clicks (AppKit needs an Objective-C object as the target)."""

    menubar: MenuBar | None = None

    def toggle_(self, _sender: object) -> None:
        type(self).menubar.on_toggle()

    def setting_(self, sender: object) -> None:
        type(self).menubar.flip(KEYS[sender.tag()])

    def recent_(self, sender: object) -> None:
        type(self).menubar.copy_recent(sender.tag())

    def openFile_(self, sender: object) -> None:
        type(self).menubar._on_open(ui.FILE_ITEMS[sender.tag()])

    def changeShortcut_(self, _sender: object) -> None:
        type(self).menubar.ask_for_shortcut()

    def permissions_(self, _sender: object) -> None:
        type(self).menubar.explain_permissions(always=True)

    def quit_(self, _sender: object) -> None:
        AppHelper.stopEventLoop()


class MenuBar:
    def __init__(
        self,
        hotkey: str,
        on_toggle: Callable[[], None],
        on_change_hotkey: Callable[[str], None],
        settings: Settings,
        on_copy: Callable[[str], None] = lambda text: None,
        on_open: Callable[[str], None] = lambda item: None,
        label_for: Callable[[str], tuple[str, bool]] = lambda item: (item, True),
    ) -> None:
        """on_copy: copies a dictation chosen from the Recent menu to the clipboard.

        on_open: opens the file behind one of ui.FILE_ITEMS.
        label_for: a download item's current label, and whether it can be chosen.
        """
        self._on_open = on_open
        self._label_for = lambda item: (
            label_for(item) if item in ui.DOWNLOAD_ITEMS else (item, True)
        )
        self._on_copy = on_copy
        self._recent: list = []
        self.on_toggle = on_toggle
        self._on_change_hotkey = on_change_hotkey
        self._settings = settings
        self._hotkey = hotkey
        self._state = State.IDLE
        self._style = ""
        self._result = ""

        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyAccessory  # menu bar only, no Dock icon
        )
        _Actions.menubar = self
        self._actions = _Actions.alloc().init()
        self._item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        self._icons = {state: _menu_bar_image(state) for state in State}

        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        self._status = self._add(menu, "", None)
        self._status.setEnabled_(False)
        self._toggle = self._add(menu, "", "toggle:")
        menu.addItem_(NSMenuItem.separatorItem())
        self._recent_item = self._add(menu, ui.RECENT, None)
        self._recent_menu = NSMenu.alloc().init()
        self._recent_menu.setAutoenablesItems_(False)
        self._recent_item.setSubmenu_(self._recent_menu)
        menu.addItem_(NSMenuItem.separatorItem())
        self._setting_items = {key: self._add(menu, LABELS[key], "setting:") for key in KEYS}
        for tag, item in enumerate(self._setting_items.values()):
            item.setTag_(tag)
        menu.addItem_(NSMenuItem.separatorItem())
        self._file_items = {}
        for tag, label in enumerate(ui.FILE_ITEMS):
            self._file_items[label] = self._add(menu, label, "openFile:")
            self._file_items[label].setTag_(tag)
        self._add(menu, ui.CHANGE_SHORTCUT, "changeShortcut:")
        self._add(menu, "Permissions…", "permissions:")
        menu.addItem_(NSMenuItem.separatorItem())
        self._add(menu, ui.QUIT, "quit:", "q")
        self._item.setMenu_(menu)
        self._set_recent([])
        self._refresh()

    # Called from any thread.

    def show(self, state: State, style: str = "") -> None:
        AppHelper.callAfter(self._set, state=state, style=style)

    def show_result(self, how: str) -> None:
        AppHelper.callAfter(self._set, result=ui.result(how))

    def refresh(self) -> None:
        AppHelper.callAfter(self._refresh)

    def inform(self, title: str, text: str) -> None:
        AppHelper.callAfter(self._alert, title, text, ["OK"])

    def show_history(self, entries: list) -> None:
        """entries: (time, text) pairs, newest first."""
        AppHelper.callAfter(self._set_recent, list(entries))

    def call_on_main(self, job: Callable[..., None], *args: object) -> None:
        """Hotkeys are registered with the system on the main thread."""
        AppHelper.callAfter(job, *args)

    def run(self) -> None:
        """Run the macOS event loop on the main thread until Quit."""
        AppHelper.callAfter(self.explain_permissions)
        AppHelper.runEventLoop()

    # Main thread only.

    def flip(self, key: str) -> None:
        self._settings.flip(key)
        self._refresh()
        if key == AUTO_TYPE and self._settings.is_on(key):
            self.explain_permissions()

    def copy_recent(self, index: int) -> None:
        if 0 <= index < len(self._recent):
            self._on_copy(self._recent[index][1])

    def _set_recent(self, entries: list) -> None:
        self._recent = entries
        self._recent_menu.removeAllItems()
        for index, (when, text) in enumerate(entries):
            self._add(self._recent_menu, ui.recent_label(when, text), "recent:").setTag_(index)
        self._recent_item.setEnabled_(bool(entries))

    def ask_for_shortcut(self) -> None:
        field = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 240, 24))
        field.setStringValue_(friendly(self._hotkey))
        answer = self._alert(ui.ASK_TITLE, ui.ASK_TEXT, [ui.SAVE, ui.CANCEL], accessory=field)
        if answer != OK:
            return
        try:
            hotkey = parse(field.stringValue())
        except ValueError as e:
            self._alert(ui.REJECTED, str(e), ["OK"])
            return
        self._on_change_hotkey(hotkey)
        self._hotkey = hotkey
        self._refresh()

    def confirm(self, title: str, text: str, yes: str) -> bool:
        """Called on the main thread, from a menu item."""
        return self._alert(title, text, [yes, ui.CANCEL]) == OK

    def explain_permissions(self, always: bool = False) -> None:
        if not self._settings.config.types or may_type():
            if always:
                self._alert("All set", "Jargon has the permissions it needs.", ["OK"])
            return
        name = typing_permission()
        answer = self._alert(
            "Jargon needs permission to type",
            f"Until then, text goes to the clipboard.\n\nUnder {name}, click +, choose Jargon from "
            "Applications and turn it on. Then quit Jargon from this menu and open it again.",
            ["Open Settings", "Later"],
        )
        if answer == OK:  # a list without a known link opens Privacy & Security
            url = NSURL.URLWithString_(SETTINGS_URL + PANES.get(name, ""))
            NSWorkspace.sharedWorkspace().openURL_(url)

    def _set(self, state: State | None = None, result: str | None = None, style: str = "") -> None:
        if state is not None:
            self._state, self._style = state, style
            if state is not State.IDLE:
                self._result = ""
        if result is not None:
            self._result = result
        self._refresh()

    def _refresh(self) -> None:
        shortcut = describe(self._hotkey)
        self._item.button().setImage_(self._icons[self._state])
        self._status.setTitle_(ui.status(self._state, self._result, shortcut, self._style))
        self._toggle.setTitle_(ui.toggle_label(self._state, shortcut))
        self._toggle.setEnabled_(self._state in (State.IDLE, State.RECORDING))
        for key, item in self._setting_items.items():
            item.setEnabled_(self._settings.is_available(key))
            item.setState_(int(self._settings.is_on(key)))  # checkmark
        for label, item in self._file_items.items():
            title, enabled = self._label_for(label)
            item.setTitle_(title)
            item.setEnabled_(enabled)

    def _add(self, menu: NSMenu, title: str, action: str | None, key: str = "") -> NSMenuItem:
        entry = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, key)
        entry.setTarget_(self._actions)
        menu.addItem_(entry)
        return entry

    @staticmethod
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
    ui.microphone("#000000" if template else ui.COLOURS[state], 36).save(png, "PNG")
    data = png.getvalue()
    image = NSImage.alloc().initWithData_(NSData.dataWithBytes_length_(data, len(data)))
    image.setSize_(NSMakeSize(18, 18))
    image.setTemplate_(template)
    return image
