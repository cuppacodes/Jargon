import ctypes
import sys
import threading
from ctypes import byref, c_uint32, c_void_p

import pytest

if sys.platform != "darwin":
    pytest.skip("macOS only", allow_module_level=True)

from jargon import hotkey_macos as hk
from jargon import output

HOTKEY = "<ctrl>+<alt>+<shift>+<f12>"  # unlikely to be taken on the machine running the tests


def press() -> None:
    """Deliver the event macOS sends when the hotkey is pressed."""
    event = c_void_p()
    create = hk.carbon.CreateEvent
    create.argtypes = [c_void_p, c_uint32, c_uint32, ctypes.c_double, c_uint32, c_void_p]
    create(None, hk.KEYBOARD_CLASS, hk.HOTKEY_PRESSED, 0, 0, byref(event))
    send = hk.carbon.SendEventToEventTarget
    send.argtypes = [c_void_p, c_void_p]
    send(event, hk.carbon.GetApplicationEventTarget())


def test_codes():
    assert hk.codes("<ctrl>+<alt>+<space>") == (49, 0x1800)
    assert hk.codes("<cmd>+<shift>+<f5>") == (96, 0x300)
    assert hk.codes("<ctrl>+j")[1] == 0x1000


def test_each_press_calls_back_once_until_stopped():
    calls = threading.Semaphore(0)
    stop = hk.listen(HOTKEY, calls.release)
    press()
    assert calls.acquire(timeout=2)
    assert not calls.acquire(timeout=0.1)
    press()
    assert calls.acquire(timeout=2)
    stop()
    press()
    assert not calls.acquire(timeout=0.1)


def test_keyboard_layout_is_read_before_typing_starts(monkeypatch):
    """macOS kills apps that read the layout off the main thread."""
    from pynput import keyboard

    made_on, typed = [], []

    class Controller:
        def __init__(self):
            made_on.append(threading.current_thread())

        def type(self, text):
            typed.append(text)

    monkeypatch.setattr(keyboard, "Controller", Controller)
    monkeypatch.setattr(output, "may_type", lambda: True)
    output._keyboard.cache_clear()
    try:
        deliver = output.make_output("type")
        worker = threading.Thread(target=deliver, args=["hello"])
        worker.start()
        worker.join()
    finally:
        output._keyboard.cache_clear()
    assert made_on == [threading.main_thread()]
    assert typed == ["hello "]
