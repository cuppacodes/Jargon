"""Let the packaged Linux app find the PortAudio library and wl-clipboard it ships with."""

import ctypes.util
import os
import sys

_bundle = sys._MEIPASS
os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", ""), os.path.join(_bundle, "bin")])

_find_library = ctypes.util.find_library


def _find_bundled(name):
    if name == "portaudio":
        return os.path.join(_bundle, "libportaudio.so.2")
    return _find_library(name)


ctypes.util.find_library = _find_bundled
