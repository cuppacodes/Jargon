"""macOS menu-bar icon: state, last result, shortcut, permissions and Quit."""

from __future__ import annotations

from collections.abc import Callable

from AppKit import (
    NSAlert,
    NSApplication,
    NSApplicationActivationPolicyAccessory,
    NSMakeRect,
    NSMenu,
    NSMenuItem,
    NSStatusBar,
    NSTextField,
    NSVariableStatusItemLength,
    NSWorkspace,
)
from Foundation import NSURL, NSObject
from PyObjCTools import AppHelper

from jargon.daemon import State
from jargon.hotkey import describe, friendly, missing_macos_permissions, parse
from jargon.settings import AUTO_TYPE, KEYS, LABELS, Settings

ICONS = {State.IDLE: "🎙", State.RECORDING: "🔴", State.TRANSCRIBING: "⏳"}
RESULTS = {"copied": "Copied — press ⌘V to paste", "typed": "Typed"}
SETTINGS_URL = "x-apple.systempreferences:com.apple.preference.security"
PANES = {"Input Monitoring": "?Privacy_ListenEvent", "Accessibility": "?Privacy_Accessibility"}
OK = 1000  # NSAlertFirstButtonReturn


class _Actions(NSObject):
    """Receives menu clicks (AppKit needs an Objective-C object as the target)."""

    menubar: MenuBar | None = None

    def toggle_(self, _sender: object) -> None:
        type(self).menubar.on_toggle()

    def setting_(self, sender: object) -> None:
        type(self).menubar.flip(KEYS[sender.tag()])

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
    ) -> None:
        self.on_toggle = on_toggle
        self._on_change_hotkey = on_change_hotkey
        self._settings = settings
        self._hotkey = hotkey
        self._state = State.IDLE
        self._result = ""

        NSApplication.sharedApplication().setActivationPolicy_(
            NSApplicationActivationPolicyAccessory  # menu bar only, no Dock icon
        )
        _Actions.menubar = self
        self._actions = _Actions.alloc().init()
        self._item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)

        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        self._status = self._add(menu, "", None)
        self._status.setEnabled_(False)
        self._toggle = self._add(menu, "", "toggle:")
        menu.addItem_(NSMenuItem.separatorItem())
        self._setting_items = {key: self._add(menu, LABELS[key], "setting:") for key in KEYS}
        for tag, item in enumerate(self._setting_items.values()):
            item.setTag_(tag)
        menu.addItem_(NSMenuItem.separatorItem())
        self._add(menu, "Change shortcut…", "changeShortcut:")
        self._add(menu, "Permissions…", "permissions:")
        menu.addItem_(NSMenuItem.separatorItem())
        self._add(menu, "Quit Jargon", "quit:", "q")
        self._item.setMenu_(menu)
        self._refresh()

    # Called from any thread.

    def show(self, state: State) -> None:
        AppHelper.callAfter(self._set, state=state)

    def show_result(self, how: str) -> None:
        AppHelper.callAfter(self._set, result=RESULTS.get(how, ""))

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

    def ask_for_shortcut(self) -> None:
        field = NSTextField.alloc().initWithFrame_(NSMakeRect(0, 0, 240, 24))
        field.setStringValue_(friendly(self._hotkey))
        answer = self._alert(
            "Change shortcut",
            "Type modifiers and a key joined by +, e.g. ctrl+option+j or cmd+shift+space.",
            ["Save", "Cancel"],
            accessory=field,
        )
        if answer != OK:
            return
        try:
            hotkey = parse(field.stringValue())
        except ValueError as e:
            self._alert("That shortcut didn't work", str(e), ["OK"])
            return
        self._on_change_hotkey(hotkey)
        self._hotkey = hotkey
        self._refresh()

    def explain_permissions(self, always: bool = False) -> None:
        missing = missing_macos_permissions(self._settings.config.types)
        if not missing and not always:
            return
        if not missing:
            self._alert("All set", "Jargon has the permissions it needs.", ["OK"])
            return
        uses = {"Input Monitoring": "to hear the shortcut"}
        typing = "to type for you (otherwise text goes to the clipboard)"
        steps = "\n".join(f"• {name}: {uses.get(name, typing)}" for name in missing)
        answer = self._alert(
            "Jargon needs permission",
            f"{steps}\n\nIn each list, click +, choose Jargon from Applications and turn it on. "
            "Then quit Jargon from this menu and open it again.",
            ["Open Settings", "Later"],
        )
        if answer == OK:
            for name in missing:  # panes without a known link open Privacy & Security
                url = NSURL.URLWithString_(SETTINGS_URL + PANES.get(name, ""))
                NSWorkspace.sharedWorkspace().openURL_(url)

    def _set(self, state: State | None = None, result: str | None = None) -> None:
        if state is not None:
            self._state = state
            if state is not State.IDLE:
                self._result = ""
        if result is not None:
            self._result = result
        self._refresh()

    def _refresh(self) -> None:
        key = describe(self._hotkey)
        status = {
            State.IDLE: self._result or f"Ready — press {key} to dictate",
            State.RECORDING: f"Recording… press {key} to stop",
            State.TRANSCRIBING: "Transcribing…",
        }[self._state]
        self._item.button().setTitle_(ICONS[self._state])
        self._status.setTitle_(status)
        verb = "Stop" if self._state is State.RECORDING else "Start"
        self._toggle.setTitle_(f"{verb} dictation  ({key})")
        self._toggle.setEnabled_(self._state is not State.TRANSCRIBING)
        for key, item in self._setting_items.items():
            item.setEnabled_(self._settings.is_available(key))
            item.setState_(int(self._settings.is_on(key)))  # checkmark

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
