"""The Linux top-bar icon: draws the shared menu (menu.py) over D-Bus.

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
from jargon.menu import Item, Menu

log = logging.getLogger(__name__)

WATCHER = "org.kde.StatusNotifierWatcher"
ITEM = "org.kde.StatusNotifierItem"
ITEM_PATH = "/StatusNotifierItem"
MENU = "com.canonical.dbusmenu"
MENU_PATH = "/MenuBar"
PROPERTIES = "org.freedesktop.DBus.Properties"
FIRST_CHILD = 100  # a submenu's entries (Recent): 100, 101, ...; the menu's own are 1, 2, ...


def pixmap(colour: str, size: int) -> list:
    """The microphone as StatusNotifierItem wants it: width, height, ARGB bytes."""
    rgba = ui.microphone(colour, size).tobytes()
    argb = bytearray(len(rgba))
    argb[0::4], argb[1::4], argb[2::4], argb[3::4] = rgba[3::4], rgba[0::4], rgba[1::4], rgba[2::4]
    return [size, size, bytes(argb)]


class Tray:
    """Draws the menu (menu.Menu) in the top bar. Items run outside the D-Bus event loop, as
    the boxes they may open wait for the user."""

    asks_permission = False

    def __init__(self, menu: Menu) -> None:
        self._menu = menu
        self._revision = 1
        self._shape: list[int] = []  # the entry ids, to see when the layout changes
        self._icons = {s: [pixmap(c, size) for size in (24, 48)] for s, c in ui.COLOURS.items()}
        self._loop = asyncio.new_event_loop()
        self._quit = asyncio.Event()
        self._bus: MessageBus | None = None

    # Called from any thread.

    def redraw(self) -> None:
        self._loop.call_soon_threadsafe(self._redraw)

    def post(self, job: Callable[..., None], *args: object) -> None:
        job(*args)

    def inform(self, title: str, text: str) -> None:
        notify_linux.inform(title, text)

    def confirm(self, title: str, text: str, yes: str) -> bool:
        return notify_linux.confirm(title, text, yes)

    def ask(self, title: str, text: str, value: str) -> str | None:
        return notify_linux.ask(title, text, value)

    def tell(self, title: str, text: str) -> None:
        notify_linux.tell(title, text)

    def explain_typing(self, always: bool) -> None:
        notify_linux.explain_typing()

    def quit(self) -> None:
        self._loop.call_soon_threadsafe(self._quit.set)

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

    def _redraw(self) -> None:
        layout = self._layout()
        self._emit(ITEM_PATH, ITEM, "NewIcon")
        if list(layout) != self._shape:  # Recent changed: the desktop reads it all again
            self._shape = list(layout)
            self._revision += 1
            self._emit(MENU_PATH, MENU, "LayoutUpdated", "ui", [self._revision, 0])
        else:
            entries = [[i, _entry(item)] for i, (item, _) in layout.items() if item]
            self._emit(MENU_PATH, MENU, "ItemsPropertiesUpdated", "a(ia{sv})a(ias)", [entries, []])

    def _emit(self, path: str, interface: str, name: str, signature: str = "", body=()) -> None:
        if self._bus and self._bus.connected:
            self._bus.send(Message.new_signal(path, interface, name, signature, list(body)))

    def _layout(self) -> dict[int, tuple[Item | None, list[int]]]:
        """Every entry by id, with the ids of its children; 0 is the menu itself."""
        layout: dict[int, tuple[Item | None, list[int]]] = {0: (None, [])}
        child = FIRST_CHILD
        for i, item in enumerate(self._menu.view().items, start=1):
            layout[0][1].append(i)
            layout[i] = (item, [])
            for kid in item.children or ():
                layout[i][1].append(child)
                layout[child] = (kid, [])
                child += 1
        return layout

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
            "IconPixmap": Variant("a(iiay)", self._icons[self._menu.view().state]),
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
        layout = self._layout()
        match msg.member:
            case "GetLayout":

                def node(i: int) -> list:
                    item, kids = layout[i]
                    properties = _entry(item) if item else _SUBMENU
                    return [i, properties, [Variant("(ia{sv}av)", node(k)) for k in kids]]

                parent = msg.body[0] if msg.body[0] in layout else 0
                return Message.new_method_return(msg, "u(ia{sv}av)", [self._revision, node(parent)])
            case "GetGroupProperties":
                wanted = msg.body[0] or [i for i in layout if i]
                found = [[i, _entry(layout[i][0])] for i in wanted if layout.get(i, (None,))[0]]
                return Message.new_method_return(msg, "a(ia{sv})", [found])
            case "AboutToShow":
                self._menu.reread_hotkey()
                return Message.new_method_return(msg, "b", [False])
            case "AboutToShowGroup":
                self._menu.reread_hotkey()
                return Message.new_method_return(msg, "aiai", [[], []])
            case "Event":
                self._on_event(layout, msg.body[0], msg.body[1])
                return Message.new_method_return(msg)
            case "EventGroup":
                for entry_id, event, *_ in msg.body[0]:
                    self._on_event(layout, entry_id, event)
                return Message.new_method_return(msg, "ai", [[]])
        return None

    def _on_event(self, layout: dict, entry_id: int, event: str) -> None:
        item = layout.get(entry_id, (None,))[0]
        if event == "clicked" and item and item.run and item.enabled:
            self._loop.run_in_executor(None, item.run)


_SUBMENU = {"children-display": Variant("s", "submenu")}


def _entry(item: Item) -> dict[str, Variant]:
    """A menu entry's dbusmenu properties."""
    if item.line:
        return {"type": Variant("s", "separator")}
    properties = {"label": Variant("s", item.label), "enabled": Variant("b", item.enabled)}
    if item.checked is not None:
        properties["toggle-type"] = Variant("s", "checkmark")
        properties["toggle-state"] = Variant("i", int(item.checked))
    if item.children is not None:
        properties |= _SUBMENU
    return properties
