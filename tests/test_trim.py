import numpy as np

from jargon.trim import SAMPLE_RATE, find_phrase_end, trim_silence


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


def test_phrase_end_after_pause():
    audio = np.concatenate([tone(1), silence(1)])
    end = find_phrase_end(audio)
    assert end is not None
    assert 1.0 <= end / SAMPLE_RATE <= 1.25  # just after the speech, before the rest


def test_no_phrase_end_while_still_speaking_or_short_pause():
    assert find_phrase_end(tone(2)) is None
    assert find_phrase_end(np.concatenate([tone(1), silence(0.3)])) is None


def test_no_phrase_end_in_pure_silence():
    assert find_phrase_end(silence(3)) is None


def hiss(seconds: float, level: float) -> np.ndarray:
    rng = np.random.default_rng(0)
    return rng.normal(0, level, int(SAMPLE_RATE * seconds)).astype(np.float32)


def test_hears_a_quiet_microphone():
    # Speech peaking around 0.005 RMS over faint hiss, as from a mic with low gain.
    audio = hiss(4, 0.0003) + np.concatenate([silence(1), tone(1.5, 0.007), silence(1.5)])
    trimmed = trim_silence(audio)
    assert trimmed is not None
    assert 1.5 <= len(trimmed) / SAMPLE_RATE <= 1.95


def test_background_noise_alone_is_not_speech():
    assert trim_silence(hiss(3, 0.003)) is None
    assert trim_silence(hiss(3, 0.0015)) is None


def test_a_loud_microphone_is_held_to_the_usual_bar():
    # Steady room noise just under the usual threshold isn't speech.
    assert trim_silence(hiss(3, 0.008)) is None


def test_quiet_phrases_are_found():
    audio = hiss(2.5, 0.0003) + np.concatenate([tone(1, 0.007), silence(1.5)])
    assert find_phrase_end(audio) is not None
