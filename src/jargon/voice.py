"""Telling your voice from others' (optional): a voiceprint, and a filter that silences speech
that doesn't sound like it.

The model (WeSpeaker CAM++, downloads.VOICE) turns 1.5 s of speech into 512 numbers that
describe how the voice sounds; stretches of the same voice point the same way, so the cosine
of two is high. Your voiceprint is set up from a passage read aloud, and learns from each
dictation's stretches that were clearly you. It is 512 numbers in a file, never audio.

Its input is Kaldi's filterbank features, computed here in NumPy (checked against
kaldi-native-fbank to within rounding).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import numpy as np

from jargon import config as cfg
from jargon.idle import Idle
from jargon.trim import loud_frames

log = logging.getLogger(__name__)

SAMPLE_RATE = 16_000
WINDOW = int(1.5 * SAMPLE_RATE)  # what the voice is judged on
STEP = int(0.5 * SAMPLE_RATE)  # windows overlap: each half second is judged up to three times
SHORTEST = int(1.0 * SAMPLE_RATE)  # anything shorter is too little to judge, and is kept
VOICED = 0.3  # a window with less speech than this (a share of it) is not judged
# Cosine with the voiceprint. Measured on LibriSpeech's 40 test speakers, each set up from 30 s
# read aloud. Single 1.5 s windows: 0.2% of a speaker's own fell below 0.35, 2.8% of others'
# above. Dictations of you, someone else, you, through Parakeet: 0.1% of their words got in,
# and your word errors were 3.8% (57% without the filter); alone, 2.2% with or without it.
MATCH = 0.35
SURE = 0.6  # only windows this close (and mostly speech) are learned from
LEARNED_WEIGHT = 20  # learned windows count fully against the passage after about this many
LEARNING_RATE = 1 / 200  # the learned part follows the latest few minutes of speech
ENOUGH_TO_LEARN = 10  # voiced windows needed to set up: about 10 s of reading
FRAME = 400  # 25 ms
SHIFT = 160  # 10 ms
FFT = 512
MEL_BINS = 80


def features(audio: np.ndarray) -> np.ndarray:
    """Kaldi's log mel filterbank (no dither, Hamming window), less its mean: frames x 80."""
    audio = audio.astype(np.float64) * 32768  # Kaldi works on 16-bit sample values
    count = 1 + (len(audio) - FRAME) // SHIFT
    if count < 1:
        return np.zeros((0, MEL_BINS), dtype=np.float32)
    starts = np.arange(count)[:, None] * SHIFT
    frames = audio[starts + np.arange(FRAME)]
    frames = frames - frames.mean(axis=1, keepdims=True)
    previous = np.concatenate([frames[:, :1], frames[:, :-1]], axis=1)
    frames = (frames - 0.97 * previous) * np.hamming(FRAME)
    power = np.abs(np.fft.rfft(frames, FFT)) ** 2
    energies = power[:, : FFT // 2] @ _mel_banks().T
    logs = np.log(np.maximum(energies, np.finfo(np.float32).eps))
    return (logs - logs.mean(axis=0)).astype(np.float32)


@cache
def _mel_banks() -> np.ndarray:
    """Kaldi's triangular mel filters, 20 Hz to 8 kHz: 80 x 256."""

    def mel(hz: np.ndarray | float) -> np.ndarray:
        return 1127 * np.log(1 + np.asarray(hz) / 700)

    low, high = mel(20), mel(SAMPLE_RATE / 2)
    edges = low + np.arange(MEL_BINS + 2) * (high - low) / (MEL_BINS + 1)
    bins = mel(np.arange(FFT // 2) * SAMPLE_RATE / FFT)
    left, centre, right = edges[:-2, None], edges[1:-1, None], edges[2:, None]
    up, down = (bins - left) / (centre - left), (right - bins) / (right - centre)
    return np.maximum(0, np.minimum(up, down))


# The voiceprint


@dataclass
class Voiceprint:
    """The passage's voice, and what was learned since. The passage always counts for at least
    half, so the print can't drift to someone else's voice."""

    read: np.ndarray  # unit vector, from the passage
    learned: np.ndarray  # unit-ish average of windows that were clearly you
    count: int = 0  # windows learned from

    def vector(self) -> np.ndarray:
        weight = self.count / (self.count + LEARNED_WEIGHT)
        return _unit(self.read + weight * self.learned)

    def learned_seconds(self) -> float:
        """About how much of your speech it has learned from: windows overlap, so each adds
        about one STEP."""
        return self.count * STEP / SAMPLE_RATE

    def learn(self, embeddings: np.ndarray) -> None:
        for embedding in embeddings:
            self.count += 1
            rate = max(1 / self.count, LEARNING_RATE)
            self.learned = (1 - rate) * self.learned + rate * embedding


def path() -> Path:
    return cfg.data_dir() / "voiceprint.json"


def load() -> Voiceprint | None:
    """Your voiceprint, or None if there is none (or it can't be read)."""
    try:
        raw = json.loads(path().read_text())
        return Voiceprint(np.array(raw["read"]), np.array(raw["learned"]), int(raw["count"]))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, KeyError, TypeError):
        log.exception("Could not read the voiceprint; Jargon hears everyone until it's set up")
        return None


def save(voiceprint: Voiceprint) -> None:
    path().parent.mkdir(parents=True, exist_ok=True)
    raw = {
        "read": voiceprint.read.round(6).tolist(),
        "learned": voiceprint.learned.round(6).tolist(),
        "count": voiceprint.count,
    }
    path().write_text(json.dumps(raw))


def forget() -> None:
    path().unlink(missing_ok=True)
    log.info("Forgot the voiceprint")


# Hearing


class Voice:
    """The voice model, loaded on first use and unloaded when idle."""

    def __init__(self, threads: int = 4, idle_seconds: float = 600) -> None:
        self._model = Idle("voice model", lambda _: _Model(threads), idle_seconds)

    def unload(self) -> None:
        self._model.unload()

    def set_up(self, audio: np.ndarray) -> Voiceprint:
        """A voiceprint from a passage read aloud. Raises ValueError if too little was heard."""
        windows = [w for w in _windows(audio) if _voiced(w) >= VOICED]
        if len(windows) < ENOUGH_TO_LEARN:
            raise ValueError("too little speech")
        read = _unit(self._embed(windows).mean(axis=0))
        return Voiceprint(read, np.zeros_like(read))

    def only_mine(self, audio: np.ndarray, voiceprint: Voiceprint) -> np.ndarray:
        """The audio with stretches that don't sound like you silenced; learns from those that
        clearly do."""
        if len(audio) < SHORTEST:
            return audio
        starts = _starts(len(audio))
        windows = [audio[s : s + WINDOW] for s in starts]
        voiced = np.array([_voiced(w) for w in windows])
        judged = voiced >= VOICED
        if not judged.any():
            return audio
        embeddings = np.zeros((len(windows), 512), dtype=np.float32)
        embeddings[judged] = self._embed([w for w, j in zip(windows, judged, strict=True) if j])
        scores = embeddings @ voiceprint.vector()
        keep = _keep(len(audio), starts, scores, judged)
        voiceprint.learn(embeddings[judged & (scores >= SURE) & (voiced >= 0.6)])
        dropped = 1 - keep.mean()
        if dropped:
            log.info("Silenced %.0f%% that didn't sound like you", dropped * 100)
        return (audio * keep).astype(np.float32)

    def _embed(self, windows: list[np.ndarray]) -> np.ndarray:
        """Unit vectors, one per window (all the same length, or one window)."""
        feats = np.stack([features(w) for w in windows])
        return self._model.use(None, lambda model: model.embed(feats))


class _Model:
    def __init__(self, threads: int) -> None:
        import onnxruntime as ort

        from jargon.downloads import VOICE

        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(
            str(VOICE.folder() / VOICE.files[0]), options, providers=["CPUExecutionProvider"]
        )

    def embed(self, feats: np.ndarray) -> np.ndarray:
        embeddings = self.session.run(None, {"feats": feats})[0]
        return embeddings / np.linalg.norm(embeddings, axis=1, keepdims=True)


def _starts(length: int) -> list[int]:
    """Window starts every STEP, the last one ending at the end."""
    if length <= WINDOW:
        return [0]
    starts = list(range(0, length - WINDOW + 1, STEP))
    if starts[-1] != length - WINDOW:
        starts.append(length - WINDOW)
    return starts


def _windows(audio: np.ndarray) -> list[np.ndarray]:
    return [audio[s : s + WINDOW] for s in _starts(len(audio))] if len(audio) >= WINDOW else []


def _keep(length: int, starts: list[int], scores: np.ndarray, judged: np.ndarray) -> np.ndarray:
    """0 or 1 for each sample, faded over 20 ms. Each STEP of audio is judged by the average
    score of the judged windows over it; with none, it is kept (it is mostly silence)."""
    slots = -(-length // STEP)
    total, count = np.zeros(slots), np.zeros(slots)
    for start, score, j in zip(starts, scores, judged, strict=True):
        if j:
            first, last = start // STEP, -(-(start + WINDOW) // STEP)
            total[first:last] += score
            count[first:last] += 1
    # Widening what's kept by 0.25 or 0.5 s, so a cut can't fall inside your word, was worse:
    # more of their words got in, and fewer of yours came out right.
    kept = (count == 0) | (total >= MATCH * np.maximum(count, 1))
    mask = np.repeat(kept.astype(np.float32), STEP)[:length]
    fade = np.ones(int(0.02 * SAMPLE_RATE)) / int(0.02 * SAMPLE_RATE)
    return np.convolve(mask, fade, mode="same").astype(np.float32)


def _voiced(window: np.ndarray) -> float:
    return float(loud_frames(window, int(0.02 * SAMPLE_RATE)).mean())


def _unit(vector: np.ndarray) -> np.ndarray:
    return vector / np.linalg.norm(vector)


Listen = Callable[[np.ndarray], np.ndarray]
