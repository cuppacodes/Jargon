"""Linux top-bar icon: state, last result, settings, shortcut and Quit (as on macOS).

Speaks the two D-Bus interfaces desktops use for this, StatusNotifierItem (the icon) and
dbusmenu (its menu). Ubuntu shows them out of the box; plain GNOME needs the AppIndicator
extension, and without it Jargon simply runs with no icon.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from dbus_fast import Message, MessageType, Variant
from dbus_fast.aio import MessageBus

from jargon import notify_linux, ui
from jargon.daemon import State
from jargon.hotkey import describe, friendly, parse
from jargon.settings import AUTO_TYPE, KEYS, LABELS, Settings

log = logging.getLogger(__name__)

WATCHER = "org.kde.StatusNotifierWatcher"
ITEM = "org.kde.StatusNotifierItem"
ITEM_PATH = "/StatusNotifierItem"
MENU = "com.canonical.dbusmenu"
MENU_PATH = "/MenuBar"
PROPERTIES = "org.freedesktop.DBus.Properties"

# Menu entry ids.
STATUS_LINE, TOGGLE, LINE_1, LINE_2, CHANGE_SHORTCUT, LINE_3, QUIT, RECENT, LINE_0 = range(1, 10)
SETTINGS = dict(enumerate(KEYS, start=10))
FILES = dict(enumerate(ui.FILE_ITEMS, start=20))  # "Edit vocabulary…" and the like
FIRST_RECENT = 100  # the Recent submenu's entries: 100, 101, ...


def pixmap(colour: str, size: int) -> list:
    """The microphone as StatusNotifierItem wants it: width, height, ARGB bytes."""
    rgba = ui.microphone(colour, size).tobytes()
    argb = bytearray(len(rgba))
    argb[0::4], argb[1::4], argb[2::4], argb[3::4] = rgba[3::4], rgba[0::4], rgba[1::4], rgba[2::4]
    return [size, size, bytes(argb)]


class Tray:
    def __init__(
        self,
        hotkey: Callable[[], str],
        on_toggle: Callable[[], None],
        on_change_hotkey: Callable[[str], None],
        settings: Settings,
        on_copy: Callable[[str], None] = lambda text: None,
        on_open: Callable[[str], None] = lambda item: None,
        label_for: Callable[[str], tuple[str, bool]] = lambda item: (item, True),
    ) -> None:
        """hotkey: reads the current one, e.g. '<ctrl>+<alt>+j' (GNOME may change it any time).

        on_copy: copies a dictation chosen from the Recent menu to the clipboard.
        on_open: opens the file behind one of ui.FILE_ITEMS.
        label_for: a download item's current label, and whether it can be chosen.
        """
        self._on_open = on_open
        self._label_for = lambda item: (
            label_for(item) if item in ui.DOWNLOAD_ITEMS else (item, True)
        )
        self._on_copy = on_copy
        self._recent: list = []
        self._revision = 1
        self._read_hotkey = hotkey
        self._hotkey = hotkey()
        self._on_toggle = on_toggle
        self._on_change_hotkey = on_change_hotkey
        self._settings = settings
        self._state = State.IDLE
        self._style = ""
        self._result = ""
        self._icons = {s: [pixmap(c, size) for size in (24, 48)] for s, c in ui.COLOURS.items()}
        self._loop = asyncio.new_event_loop()
        self._quit = asyncio.Event()
        self._bus: MessageBus | None = None

    # Called from any thread.

    def show(self, state: State, style: str = "") -> None:
        self._loop.call_soon_threadsafe(self._set_state, state, style)

    def show_result(self, how: str) -> None:
        self._loop.call_soon_threadsafe(self._set_result, ui.result(how))

    def refresh(self) -> None:
        self._loop.call_soon_threadsafe(self._refresh_menu)

    def inform(self, title: str, text: str) -> None:
        notify_linux.inform(title, text)

    def confirm(self, title: str, text: str, yes: str) -> bool:
        return notify_linux.confirm(title, text, yes)

    def call_on_main(self, job: Callable[..., None], *args: object) -> None:
        job(*args)

    def show_history(self, entries: list) -> None:
        """entries: (time, text) pairs, newest first."""
        self._loop.call_soon_threadsafe(self._set_recent, list(entries))

    def run(self) -> None:
        """Show the icon and block until Quit."""
        self._loop.run_until_complete(self._main())

    # Everything below runs in the event loop.

    async def _main(self) -> None:
        try:
            await self._connect()
        except Exception:
            log.exception("No top-bar icon; Jargon still works without it")
        await self._quit.wait()
        if self._bus:
            self._bus.disconnect()

    async def _connect(self) -> None:
        self._bus = await MessageBus().connect()
        self._bus.add_message_handler(self._handle)
        # The top bar can start after Jargon (at login) or restart: register again when it does.
        rule = f"type='signal',member='NameOwnerChanged',arg0='{WATCHER}'"
        bus_name = "org.freedesktop.DBus"
        await self._bus.call(
            Message(
                bus_name, "/org/freedesktop/DBus", bus_name, "AddMatch", signature="s", body=[rule]
            )
        )
        self._register()

    def _register(self) -> None:
        self._bus.send(
            Message(
                WATCHER,
                "/StatusNotifierWatcher",
                WATCHER,
                "RegisterStatusNotifierItem",
                signature="s",
                body=[self._bus.unique_name],
            )
        )

    def _set_state(self, state: State, style: str = "") -> None:
        self._state, self._style = state, style
        if state is not State.IDLE:
            self._result = ""
        self._emit(ITEM_PATH, ITEM, "NewIcon")
        self._refresh_menu()

    def _set_result(self, result: str) -> None:
        self._result = result
        self._refresh_menu()

    def _set_recent(self, entries: list) -> None:
        self._recent = entries
        self._revision += 1
        self._emit(MENU_PATH, MENU, "LayoutUpdated", "ui", [self._revision, 0])

    def _refresh_menu(self) -> None:
        entries = [[i, props] for i, props in self._entries().items()]
        self._emit(MENU_PATH, MENU, "ItemsPropertiesUpdated", "a(ia{sv})a(ias)", [entries, []])

    def _emit(self, path: str, interface: str, name: str, signature: str = "", body=()) -> None:
        if self._bus and self._bus.connected:
            self._bus.send(Message.new_signal(path, interface, name, signature, list(body)))

    # What the icon and menu look like.

    def _entries(self) -> dict[int, dict[str, Variant]]:
        def entry(label: str, enabled: bool = True) -> dict[str, Variant]:
            return {"label": Variant("s", label), "enabled": Variant("b", enabled)}

        def checkbox(key: str) -> dict[str, Variant]:
            return entry(LABELS[key], self._settings.is_available(key)) | {
                "toggle-type": Variant("s", "checkmark"),
                "toggle-state": Variant("i", int(self._settings.is_on(key))),
            }

        line = {"type": Variant("s", "separator")}
        shortcut = describe(self._hotkey) if self._hotkey else ""
        toggle = ui.toggle_label(self._state, shortcut)
        return {
            STATUS_LINE: entry(
                ui.status(self._state, self._result, shortcut, self._style), enabled=False
            ),
            TOGGLE: entry(toggle, self._state in (State.IDLE, State.RECORDING)),
            LINE_0: line,
            RECENT: entry(ui.RECENT, bool(self._recent))
            | {"children-display": Variant("s", "submenu")},
            **{
                FIRST_RECENT + n: entry(ui.recent_label(when, text))
                for n, (when, text) in enumerate(self._recent)
            },
            LINE_1: line,
            **{i: checkbox(key) for i, key in SETTINGS.items()},
            LINE_2: line,
            **{i: entry(*self._label_for(label)) for i, label in FILES.items()},
            CHANGE_SHORTCUT: entry(ui.CHANGE_SHORTCUT),
            LINE_3: line,
            QUIT: entry(ui.QUIT),
        }

    def _properties(self, interface: str) -> dict[str, Variant]:
        if interface == MENU:
            return {
                "Version": Variant("u", 3),
                "Status": Variant("s", "normal"),
                "TextDirection": Variant("s", "ltr"),
                "IconThemePath": Variant("as", []),
            }
        return {
            "Category": Variant("s", "ApplicationStatus"),
            "Id": Variant("s", "jargon"),
            "Title": Variant("s", "Jargon"),
            "Status": Variant("s", "Active"),
            "IconName": Variant("s", ""),
            "IconPixmap": Variant("a(iiay)", self._icons[self._state]),
            "Menu": Variant("o", MENU_PATH),
            "ItemIsMenu": Variant("b", True),
        }

    # Requests from the desktop.

    def _handle(self, msg: Message) -> Message | None:
        if msg.message_type is MessageType.SIGNAL:
            if msg.member == "NameOwnerChanged" and msg.body[0] == WATCHER and msg.body[2]:
                self._register()
            return None
        if msg.message_type is not MessageType.METHOD_CALL:
            return None
        if msg.interface == PROPERTIES and msg.path in (ITEM_PATH, MENU_PATH):
            return self._handle_properties(msg)
        if msg.interface == MENU:
            return self._handle_menu(msg)
        return None

    def _handle_properties(self, msg: Message) -> Message | None:
        properties = self._properties(msg.body[0])
        if msg.member == "GetAll":
            return Message.new_method_return(msg, "a{sv}", [properties])
        if msg.member == "Get" and msg.body[1] in properties:
            return Message.new_method_return(msg, "v", [properties[msg.body[1]]])
        return None

    def _handle_menu(self, msg: Message) -> Message | None:
        entries = self._entries()
        match msg.member:
            case "GetLayout":

                def node(i: int) -> list:
                    kids = [Variant("(ia{sv}av)", node(k)) for k in self._children(i, entries)]
                    return [
                        i,
                        entries[i] if i else {"children-display": Variant("s", "submenu")},
                        kids,
                    ]

                parent = msg.body[0] if msg.body[0] in entries else 0
                return Message.new_method_return(msg, "u(ia{sv}av)", [self._revision, node(parent)])
            case "GetGroupProperties":
                wanted = msg.body[0] or entries
                found = [[i, entries[i]] for i in wanted if i in entries]
                return Message.new_method_return(msg, "a(ia{sv})", [found])
            case "AboutToShow":
                self._update_shortcut()
                return Message.new_method_return(msg, "b", [False])
            case "AboutToShowGroup":
                self._update_shortcut()
                return Message.new_method_return(msg, "aiai", [[], []])
            case "Event":
                self._on_event(msg.body[0], msg.body[1])
                return Message.new_method_return(msg)
            case "EventGroup":
                for entry_id, event, *_ in msg.body[0]:
                    self._on_event(entry_id, event)
                return Message.new_method_return(msg, "ai", [[]])
        return None

    @staticmethod
    def _children(parent: int, entries: dict) -> list[int]:
        if parent == RECENT:
            return [i for i in entries if i >= FIRST_RECENT]
        if parent == 0:
            return [i for i in entries if i < FIRST_RECENT]
        return []

    def _update_shortcut(self) -> None:
        hotkey = self._read_hotkey()
        if hotkey != self._hotkey:
            self._hotkey = hotkey
            self._refresh_menu()

    def _on_event(self, entry_id: int, event: str) -> None:
        if event != "clicked":
            return
        if entry_id == TOGGLE:
            self._loop.run_in_executor(None, self._on_toggle)  # opening the mic takes a moment
        elif key := SETTINGS.get(entry_id):
            self._settings.flip(key)
            self._refresh_menu()
            if key == AUTO_TYPE and self._settings.is_on(key):
                self._loop.run_in_executor(None, notify_linux.explain_typing)
        elif 0 <= entry_id - FIRST_RECENT < len(self._recent):
            text = self._recent[entry_id - FIRST_RECENT][1]
            self._loop.run_in_executor(None, self._on_copy, text)
        elif label := FILES.get(entry_id):
            self._loop.run_in_executor(None, self._on_open, label)
        elif entry_id == CHANGE_SHORTCUT:
            self._loop.run_in_executor(None, self.ask_for_shortcut)
        elif entry_id == QUIT:
            self._quit.set()

    def ask_for_shortcut(self) -> None:
        """The Change shortcut box (runs outside the event loop: it waits for the user)."""
        answer = notify_linux.ask(
            ui.ASK_TITLE, ui.ASK_TEXT, friendly(self._hotkey or "<ctrl>+<alt>+j")
        )
        if answer is None:
            return
        try:
            hotkey = parse(answer)
            self._on_change_hotkey(hotkey)
        except Exception as e:  # a bad shortcut, or GNOME refused it
            notify_linux.tell(ui.REJECTED, str(e))
            return
        self._loop.call_soon_threadsafe(self._update_shortcut)
