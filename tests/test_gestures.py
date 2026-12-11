import pytest

from jargon.gestures import Gestures

J = "<ctrl>+<alt>+j"


class Clock:
    """Timers that go off only when the test moves time on."""

    def __init__(self):
        self.waiting = []

    def timer(self, seconds, then):
        clock = self

        class Timer:
            daemon = False

            def start(self):
                clock.waiting.append(self)

            def cancel(self):
                clock.waiting.remove(self)

            def go(self):
                clock.waiting.remove(self)
                then()

        timer = Timer()
        timer.seconds = seconds
        return timer

    def wait(self):
        """Let the next timer go off."""
        self.waiting[0].go()


@pytest.fixture
def make(monkeypatch):
    def make(*gestures):
        clock, ran = Clock(), []
        keys = {f"{g} {J}".strip(): g or "single" for g in gestures}
        g = Gestures(keys, ran.append, timer=clock.timer)
        monkeypatch.setattr(g, "_start", ran.append)
        return g, clock, ran

    return make


def tap(gestures, times=1):
    for _ in range(times):
        gestures.press(J)
        gestures.release(J)


def test_a_press_runs_at_once_when_nothing_else_is_set(make):
    g, clock, ran = make("")
    g.press(J)
    assert ran == ["single"] and not clock.waiting
    g.press(J)  # the key repeating while held
    g.release(J)
    assert ran == ["single"]


def test_taps_wait_to_see_if_another_follows(make):
    g, clock, ran = make("", "double", "triple")
    tap(g)
    assert ran == [] and clock.waiting[0].seconds == 0.3
    clock.wait()
    assert ran == ["single"]
    tap(g, 2)
    clock.wait()
    tap(g, 3)  # the longest set: runs without waiting
    assert ran == ["single", "double", "triple"] and not clock.waiting


def test_a_tap_with_nothing_set_does_nothing(make):
    g, clock, ran = make("double")
    tap(g)
    clock.wait()
    assert ran == []
    tap(g, 2)
    assert ran == ["double"]


def test_a_hold_runs_while_still_held(make):
    g, clock, ran = make("", "hold")
    g.press(J)
    assert clock.waiting[0].seconds == 0.5
    clock.wait()
    assert ran == ["hold"]
    g.release(J)
    assert ran == ["hold"] and not clock.waiting
    tap(g)  # let go in time: a tap
    assert ran == ["hold", "single"]


def test_double_tap_and_hold_on_the_same_keys(make):
    g, clock, ran = make("double", "hold")
    tap(g, 2)
    assert ran == ["double"]
    g.press(J)
    clock.wait()
    assert ran == ["double", "hold"]


def test_without_releases_presses_are_taps(make):
    g, clock, ran = make("", "double", "hold")  # Linux has no holds; one set is ignored
    g.press(J, releases=False)
    g.press(J, releases=False)
    assert ran == ["double"]


def test_other_keys_are_ignored(make):
    g, clock, ran = make("")
    g.press("<ctrl>+k")
    g.release("<ctrl>+k")
    assert ran == [] and g.combos() == [J]
