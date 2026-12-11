"""Reading faster or slower: the length changes, the pitch doesn't."""

import numpy as np
import pytest

from jargon.stretch import Stretcher

RATE = 24_000


def tone(seconds, hz=220.0):
    t = np.arange(int(RATE * seconds)) / RATE
    return (0.5 * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def stretch(audio, speed, piece=960):
    s = Stretcher(speed)
    parts = [s.add(audio[i : i + piece]) for i in range(0, len(audio), piece)]
    return np.concatenate([*parts, s.finish()])


def pitch(audio):
    spectrum = np.abs(np.fft.rfft(audio * np.hanning(len(audio))))
    return np.fft.rfftfreq(len(audio), 1 / RATE)[np.argmax(spectrum)]


@pytest.mark.parametrize("speed", [0.75, 1.25, 1.5, 2.0])
def test_the_length_follows_the_speed_and_the_pitch_stays(speed):
    out = stretch(tone(3.0), speed)
    assert len(out) / RATE == pytest.approx(3.0 / speed, abs=0.05)
    assert pitch(out[RATE // 10 : -RATE // 10]) == pytest.approx(220, abs=3)


def test_it_is_smooth_where_pieces_meet():
    out = stretch(tone(2.0), 1.5, piece=333)
    middle = out[RATE // 10 : -RATE // 10]
    assert np.abs(np.diff(middle)).max() < 0.05  # a 220 Hz tone at 0.5 steps by under 0.03


def test_normal_speed_passes_audio_through():
    audio = tone(0.5)
    s = Stretcher(1.0)
    assert s.add(audio) is audio and len(s.finish()) == 0
