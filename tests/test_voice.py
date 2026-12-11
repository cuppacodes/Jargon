import numpy as np
import pytest

from jargon import voice
from jargon.voice import SAMPLE_RATE, Voice, Voiceprint


def tone(hz, seconds, loudness=0.3):
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return (loudness * np.sin(2 * np.pi * hz * t)).astype(np.float32)


class Pitch:
    """A stand-in model: a 'voice' is its loudest pitch, as a direction among 512."""

    def embed(self, feats):
        rows = np.zeros((len(feats), 512), dtype=np.float32)
        rows[np.arange(len(feats)), feats.mean(axis=1).argmax(axis=1)] = 1
        return rows


@pytest.fixture
def heard(monkeypatch):
    v = Voice(idle_seconds=0)
    monkeypatch.setattr(voice, "_Model", lambda threads: Pitch())
    return v


def test_features_are_kaldis_shape():
    feats = voice.features(tone(440, 1.0))
    assert feats.shape == (98, 80) and abs(feats.mean()) < 1e-4


def test_too_little_reading_is_refused(heard):
    with pytest.raises(ValueError):
        heard.set_up(tone(200, 3))


def test_only_my_voice_is_kept(heard):
    me, them = tone(200, 3), tone(2000, 3)
    mine = heard.set_up(np.concatenate([me] * 4))
    kept = heard.only_mine(np.concatenate([me, them, me]), mine)
    second = SAMPLE_RATE
    assert np.abs(kept[: 2 * second]).max() > 0.25  # mine, kept
    assert np.abs(kept[4 * second : 5 * second]).max() == 0  # theirs, silenced
    assert np.abs(kept[7 * second :]).max() > 0.25


def test_silence_and_short_sounds_are_left_alone(heard):
    mine = heard.set_up(np.concatenate([tone(200, 3)] * 4))
    quiet = np.zeros(3 * SAMPLE_RATE, dtype=np.float32)
    assert heard.only_mine(quiet, mine) is quiet
    short = tone(2000, 0.8)
    assert heard.only_mine(short, mine) is short


def test_it_learns_only_from_what_was_clearly_me(heard):
    mine = heard.set_up(np.concatenate([tone(200, 3)] * 4))
    heard.only_mine(np.concatenate([tone(200, 3), tone(2000, 3)]), mine)
    assert mine.count > 0 and mine.learned.argmax() == mine.read.argmax()


def test_the_reading_always_counts_for_at_least_half():
    read, other = np.eye(512)[0], np.eye(512)[1]
    vp = Voiceprint(read, np.zeros(512))
    vp.learn(np.tile(other, (10_000, 1)))
    assert vp.vector() @ read >= vp.vector() @ other


def test_the_voiceprint_is_kept_in_a_file():
    assert voice.load() is None
    vp = Voiceprint(np.eye(512)[0], np.eye(512)[1] * 0.5, count=7)
    voice.save(vp)
    again = voice.load()
    assert again.count == 7 and np.allclose(again.vector(), vp.vector())
    voice.forget()
    assert voice.load() is None


def test_a_damaged_voiceprint_means_no_filter():
    voice.path().parent.mkdir(parents=True, exist_ok=True)
    voice.path().write_text("{not json")
    assert voice.load() is None
