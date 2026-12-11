"""Reading aloud: one reading at a time, paused while dictating, and stopped on request."""

import threading
import time

import numpy as np
import pytest

from jargon import reader
from jargon.reader import Reader


class FakePlayer:
    def __init__(self):
        self.added, self.events = [], []
        self.played = threading.Event()
        self.played.set()

    def add(self, audio):
        self.added.append(audio)

    def ahead(self):
        return 0.0

    def play(self):
        self.events.append("play")

    def pause(self):
        self.events.append("pause")


class FakeSpeaker:
    """Speaks one piece per word, waiting for `go` before each when given."""

    def __init__(self, go=None):
        self.go, self.voices = go, []

    def speak(self, text, voice, stop):
        self.voices.append(voice)
        for _ in text.split():
            if self.go:
                self.go.wait(2)
            if stop.is_set():
                return
            yield np.zeros(10, np.float32)


@pytest.fixture
def player(monkeypatch):
    made = FakePlayer()
    monkeypatch.setattr(reader, "Player", lambda: made)
    return made


def wait_until(condition):
    deadline = time.monotonic() + 2
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_reads_the_text_then_finishes(player):
    changes, speaker = [], FakeSpeaker()
    r = Reader(lambda: speaker, 0, changes.append)
    assert r.toggle(lambda: "three short words", "p269")
    wait_until(lambda: not r.reading)
    assert len(player.added) == 3 and speaker.voices == ["p269"]
    assert changes == [True, False]


def test_nothing_to_read_does_nothing(player):
    r = Reader(FakeSpeaker, 0)
    assert not r.toggle(lambda: "  ", "p286")
    assert not r.reading


def test_pressing_again_stops_reading(player):
    go = threading.Event()
    r = Reader(lambda: FakeSpeaker(go), 0)
    r.toggle(lambda: "a long text to read", "p286")
    assert r.reading
    assert r.toggle(lambda: "never read", "p286")  # stops; doesn't start another
    go.set()
    wait_until(lambda: not r.reading)
    assert len(player.added) == 0 and "pause" in player.events


def test_dictating_holds_the_reading_until_it_is_over(player):
    go = threading.Event()
    r = Reader(lambda: FakeSpeaker(go), 0)
    r.toggle(lambda: "one two", "p286")
    r.pause()
    go.set()
    time.sleep(0.2)
    assert player.added and "play" not in player.events  # made, but not heard yet
    r.resume()
    wait_until(lambda: not r.reading)
    assert "play" in player.events and len(player.added) == 2
