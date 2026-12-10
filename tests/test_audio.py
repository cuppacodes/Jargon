import wave

import numpy as np
import pytest

from jargon.audio import read_wav


def write_wav(path, rate, channels, samples):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(channels)
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(samples.astype(np.int16).tobytes())


def test_reads_and_resamples_stereo_44k(tmp_path):
    path = tmp_path / "a.wav"
    write_wav(path, 44_100, 2, np.full(44_100 * 2, 16384))  # 1 s stereo
    audio = read_wav(str(path))
    assert audio.dtype == np.float32
    assert abs(len(audio) - 16_000) <= 1
    assert np.allclose(audio, 0.5)


def test_rejects_non_16_bit(tmp_path):
    path = tmp_path / "b.wav"
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(1)
        f.setframerate(16_000)
        f.writeframes(b"\x80" * 100)
    with pytest.raises(ValueError, match="16-bit"):
        read_wav(str(path))


def test_microphones_are_looked_at_again_for_each_recording(monkeypatch):
    from jargon import audio

    calls = []
    monkeypatch.setattr(audio.sys, "platform", "darwin")
    monkeypatch.setattr(audio.sd, "stop", lambda: calls.append("stop"))
    monkeypatch.setattr(audio.sd, "_terminate", lambda: calls.append("terminate"))
    monkeypatch.setattr(audio.sd, "_initialize", lambda: calls.append("initialize"))

    class Stream:
        def __init__(self, **kwargs):
            calls.append("open")

        def start(self):
            pass

    monkeypatch.setattr(audio.sd, "InputStream", Stream)
    audio.Recorder().start()
    assert calls == ["stop", "terminate", "initialize", "open"]
