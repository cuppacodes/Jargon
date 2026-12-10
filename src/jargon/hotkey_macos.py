"""Global hotkey on macOS through the system's own hotkey service (Carbon).

macOS matches the keys itself and reports each press once, however the keys are released or
held. Unlike watching the keyboard, this needs no permission. Call it on the main thread, which
must then run the AppKit event loop.
"""

from __future__ import annotations

import ctypes
import logging
import threading
from collections.abc import Callable
from ctypes import POINTER, byref, c_int32, c_uint32, c_void_p

log = logging.getLogger(__name__)

MODIFIERS = {"<cmd>": 1 << 8, "<shift>": 1 << 9, "<alt>": 1 << 11, "<ctrl>": 1 << 12}
KEYBOARD_CLASS = int.from_bytes(b"keyb")
HOTKEY_PRESSED = 5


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


def listen(hotkey: str, callback: Callable[[], None]) -> Callable[[], None]:
    """Call `callback` in a new thread on each press. Returns a function to stop."""

    @_Handler
    def pressed(_call: int, _event: int, _data: int) -> int:
        # Opening the microphone takes a moment; don't hold up the menu meanwhile.
        threading.Thread(target=callback, daemon=True).start()
        return 0

    target = carbon.GetApplicationEventTarget()
    event = _EventType(KEYBOARD_CLASS, HOTKEY_PRESSED)
    handler, registration = c_void_p(), c_void_p()
    carbon.InstallEventHandler(target, pressed, 1, byref(event), None, byref(handler))
    key, modifiers = codes(hotkey)
    name = _HotKeyID(int.from_bytes(b"jrgn"), 1)
    error = carbon.RegisterEventHotKey(key, modifiers, name, target, 0, byref(registration))
    if error:
        log.error("macOS refused the hotkey %s (error %d)", hotkey, error)

    def stop(_keep_alive: object = pressed) -> None:
        if registration:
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
