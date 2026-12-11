import pytest

from jargon.idle import Idle


def test_loads_on_first_use_and_keeps_it():
    loads = []
    model = Idle("model", lambda key: loads.append(key) or f"model {key}", seconds=0)
    assert model.use("a", str.upper) == "MODEL A"
    assert model.use("a", len) == 7
    assert loads == ["a"]


def test_another_key_loads_that_instead():
    loads = []
    model = Idle("rewriter", lambda key: loads.append(key) or key, seconds=0)
    model.use("small", str)
    model.use("large", str)
    model.use("large", str)
    assert loads == ["small", "large"]


def test_unloads_when_idle_and_loads_again_after():
    import threading

    loads, gone = [], threading.Event()
    model = Idle("model", lambda key: loads.append(key) or object(), seconds=0.05)
    real_unload = model.unload
    model.unload = lambda: (real_unload(), gone.set())
    model.use(None, id)
    assert gone.wait(2)
    model.use(None, id)
    assert len(loads) == 2


def test_a_failed_load_loads_again_next_time():
    tries = []

    def load(key):
        tries.append(key)
        if len(tries) == 1:
            raise OSError("not yet")
        return "ready"

    model = Idle("model", load, seconds=0)
    with pytest.raises(OSError):
        model.use(None, str)
    assert model.use(None, str) == "ready" and len(tries) == 2
