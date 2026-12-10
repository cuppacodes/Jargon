import numpy as np
import pytest

from jargon.trim import SAMPLE_RATE, even_out, find_phrase_end, prepare


def tone(seconds: float, amplitude: float = 0.5) -> np.ndarray:
    t = np.arange(int(SAMPLE_RATE * seconds)) / SAMPLE_RATE
    return (amplitude * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def silence(seconds: float) -> np.ndarray:
    return np.zeros(int(SAMPLE_RATE * seconds), dtype=np.float32)


def rms(audio: np.ndarray) -> float:
    return float(np.sqrt(np.mean(audio**2)))


def test_keeps_everything_so_a_fading_voice_is_not_cut_off():
    audio = np.concatenate([silence(2), tone(1), silence(2)])
    prepared = prepare(audio)
    assert prepared is not None
    assert len(prepared) == len(audio)


def test_lifts_a_voice_that_moves_away():
    near, far = tone(2, 0.1), tone(2, 0.005)  # 26 dB quieter
    audio = hiss(6, 0.0003) + np.concatenate([silence(1), near, far, silence(1)])
    prepared = even_out(audio)
    second = SAMPLE_RATE
    assert rms(prepared[second : 3 * second]) == pytest.approx(
        rms(audio[second : 3 * second]), rel=0.05
    )
    assert rms(prepared[4 * second : 5 * second]) > 5 * rms(audio[4 * second : 5 * second])


def test_pauses_stay_well_below_speech():
    audio = np.concatenate([tone(1, 0.1), silence(3)]) + hiss(4, 0.0003)
    prepared = even_out(audio)
    assert rms(prepared[-SAMPLE_RATE:]) < rms(prepared[:SAMPLE_RATE]) / 10


def test_steady_speech_is_left_alone():
    audio = tone(3, 0.1)
    assert np.allclose(even_out(audio), audio)


def test_silence_returns_none():
    assert prepare(silence(3)) is None


def test_too_short_sound_returns_none():
    assert prepare(np.concatenate([silence(1), tone(0.1), silence(1)])) is None


def test_empty_audio_returns_none():
    assert prepare(np.zeros(0, dtype=np.float32)) is None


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
    assert prepare(audio) is not None


def test_hears_a_very_quiet_voice():
    audio = hiss(4, 0.0001) + np.concatenate([silence(1), tone(1.5, 0.0015), silence(1.5)])
    assert prepare(audio) is not None


def test_background_noise_alone_is_not_speech():
    assert prepare(hiss(3, 0.003)) is None
    assert prepare(hiss(3, 0.0015)) is None


def test_a_loud_microphone_is_held_to_the_usual_bar():
    # Steady room noise just under the usual threshold isn't speech.
    assert prepare(hiss(3, 0.008)) is None


def test_quiet_phrases_are_found():
    audio = hiss(2.5, 0.0003) + np.concatenate([tone(1, 0.007), silence(1.5)])
    assert find_phrase_end(audio) is not None


def test_faint_audio_gets_a_chance_at_the_end():
    faint = hiss(2, 0.0002) + np.concatenate([silence(0.5), tone(1, 0.0004), silence(0.5)])
    assert prepare(faint) is None  # too faint to be sure of mid-dictation
    assert prepare(faint, last=True) is not None
    assert prepare(faint[: SAMPLE_RATE // 2], last=True) is None  # too short: noise fools the model
    assert prepare(silence(2), last=True) is None  # a muted mic
