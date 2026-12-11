"""Global hotkey on macOS through the system's own hotkey service (Carbon).

macOS matches the keys itself and reports each press once, however long the keys are held, and
its release. Unlike watching the keyboard, this needs no permission. Call it on the main
thread, which must then run the AppKit event loop.
"""

from __future__ import annotations

import ctypes
import logging
from collections.abc import Callable
from ctypes import POINTER, byref, c_int32, c_uint32, c_void_p

log = logging.getLogger(__name__)

MODIFIERS = {"<cmd>": 1 << 8, "<shift>": 1 << 9, "<alt>": 1 << 11, "<ctrl>": 1 << 12}
KEYBOARD_CLASS = int.from_bytes(b"keyb")
HOTKEY_PRESSED, HOTKEY_RELEASED = 5, 6


class _EventType(ctypes.Structure):
    _fields_ = [("event_class", c_uint32), ("kind", c_uint32)]


class _HotKeyID(ctypes.Structure):
    _fields_ = [("signature", c_uint32), ("id", c_uint32)]


_Handler = ctypes.CFUNCTYPE(c_int32, c_void_p, c_void_p, c_void_p)

carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
carbon.GetApplicationEventTarget.restype = c_void_p
carbon.InstallEventHandler.argtypes = [
    c_void_p, _Handler, ctypes.c_ulong, POINTER(_EventType), c_void_p, POINTER(c_void_p),
]  # fmt: skip
carbon.RegisterEventHotKey.argtypes = [
    c_uint32, c_uint32, _HotKeyID, c_void_p, c_uint32, POINTER(c_void_p),
]  # fmt: skip
carbon.UnregisterEventHotKey.argtypes = [c_void_p]
carbon.RemoveEventHandler.argtypes = [c_void_p]
carbon.GetEventKind.argtypes = [c_void_p]
carbon.GetEventKind.restype = c_uint32
carbon.GetEventParameter.argtypes = [
    c_void_p, c_uint32, c_uint32, c_void_p, ctypes.c_ulong, c_void_p, c_void_p,
]  # fmt: skip
DIRECT_OBJECT, HOTKEY_ID_TYPE = int.from_bytes(b"----"), int.from_bytes(b"hkid")
SIGNATURE = int.from_bytes(b"jrgn")


def listen(
    combos: list[str], press: Callable[[str], None], release: Callable[[str], None]
) -> Callable[[], None]:
    """Call press or release with the combination, on the main thread; they must return
    quickly. Returns a function to stop."""

    @_Handler
    def happened(_call: int, event: int, _data: int) -> int:
        which = _HotKeyID()
        carbon.GetEventParameter(
            event, DIRECT_OBJECT, HOTKEY_ID_TYPE, None, ctypes.sizeof(which), None, byref(which)
        )
        if 0 < which.id <= len(combos):
            report = press if carbon.GetEventKind(event) == HOTKEY_PRESSED else release
            report(combos[which.id - 1])
        return 0

    target = carbon.GetApplicationEventTarget()
    events = (_EventType * 2)(
        _EventType(KEYBOARD_CLASS, HOTKEY_PRESSED), _EventType(KEYBOARD_CLASS, HOTKEY_RELEASED)
    )
    handler = c_void_p()
    carbon.InstallEventHandler(target, happened, 2, events, None, byref(handler))
    registrations = []
    for number, hotkey in enumerate(combos, start=1):
        key, modifiers = codes(hotkey)
        registration = c_void_p()
        name = _HotKeyID(SIGNATURE, number)
        error = carbon.RegisterEventHotKey(key, modifiers, name, target, 0, byref(registration))
        if error:
            log.error("macOS refused the hotkey %s (error %d)", hotkey, error)
        else:
            registrations.append(registration)

    def stop(_keep_alive: object = happened) -> None:
        for registration in registrations:
            carbon.UnregisterEventHotKey(registration)
        carbon.RemoveEventHandler(handler)

    return stop


def codes(hotkey: str) -> tuple[int, int]:
    """'<ctrl>+<alt>+j' -> the key's code on the current keyboard layout, and a modifier mask."""
    from pynput._util.darwin import get_unicode_to_keycode_map
    from pynput._util.darwin_vks import SYMBOLS
    from pynput.keyboard import Key

    *modifiers, key = hotkey.split("+")
    mask = sum(MODIFIERS[m] for m in modifiers)
    if key.startswith("<"):
        return Key[key.strip("<>")].value.vk, mask
    us_layout = {char: code for code, char in SYMBOLS.items()}  # for layouts without Latin letters
    return (us_layout | get_unicode_to_keycode_map())[key], mask
