import numpy as np

from jargon.trim import SAMPLE_RATE, trim_silence


def tone(seconds: float, amplitude: float = 0.5) -> np.ndarray:
    t = np.arange(int(SAMPLE_RATE * seconds)) / SAMPLE_RATE
    return (amplitude * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(SAMPLE_RATE * seconds), dtype=np.float32)


def test_trims_leading_and_trailing_silence():
    audio = np.concatenate([silence(2), tone(1), silence(2)])
    trimmed = trim_silence(audio)
    assert trimmed is not None
    # 1 s of speech plus up to 0.2 s padding each side
    assert 1.0 <= len(trimmed) / SAMPLE_RATE <= 1.45


def test_keeps_quiet_gaps_inside_speech():
    audio = np.concatenate([tone(0.5), silence(1), tone(0.5)])
    trimmed = trim_silence(audio)
    assert trimmed is not None
    assert len(trimmed) == len(audio)


def test_silence_returns_none():
    assert trim_silence(silence(3)) is None


def test_too_short_sound_returns_none():
    assert trim_silence(np.concatenate([silence(1), tone(0.1), silence(1)])) is None


def test_empty_audio_returns_none():
    assert trim_silence(np.zeros(0, dtype=np.float32)) is None
