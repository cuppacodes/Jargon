"""The dictation state machine: idle -> recording -> transcribing -> idle."""

from __future__ import annotations

import enum
import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from jargon.output import Delivered, Output
from jargon.pipeline import Steps
from jargon.trim import SAMPLE_RATE, find_phrase_end, prepare

log = logging.getLogger(__name__)

PAUSE_POLL_SECONDS = 0.2


class Recorder(Protocol):
    def start(self) -> None: ...
    def take(self) -> np.ndarray: ...
    def stop(self) -> np.ndarray: ...


class Transcriber(Protocol):
    def check(self) -> None: ...
    def load(self) -> None: ...
    def transcribe(self, audio: np.ndarray) -> str: ...


class Feedback(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def done(self) -> None: ...
    def error(self) -> None: ...


@dataclass(frozen=True)
class Job:
    """What a recording is for, chosen when it starts: a style from styles.toml, and whether
    it goes to a new note."""

    style: str = "default"
    note: bool = False


NORMAL, NOTE = Job(), Job(note=True)


@dataclass(frozen=True)
class Plan:
    """How a recording's text is handled, made for its Job when it starts.

    deliver: puts the text where it goes, and says where.
    by_phrase: deliver each phrase when the speaker pauses, not the whole text at the end.
    hear: what of each piece of audio the model hears (voice.py silences others' voices).
    """

    deliver: Output
    steps: Steps = Steps()
    by_phrase: bool = False
    hear: Callable[[np.ndarray], np.ndarray] = lambda audio: audio


@dataclass
class Heard:
    """What a dictation's audio gave, so far."""

    texts: list[str] = field(default_factory=list)  # each piece, after its steps
    samples: int = 0  # recorded, for insights
    failed: bool = False
    by_phrase: bool = False  # still delivering each phrase as it comes


class State(enum.Enum):
    IDLE = "idle"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"
    REWRITING = "rewriting"  # the optional rewriter is following a style's instruction


def _in_thread(fn: Callable[[], None]) -> None:
    threading.Thread(target=fn, daemon=True).start()


class Daemon:
    def __init__(
        self,
        recorder: Recorder,
        transcriber: Transcriber,
        feedback: Feedback,
        plan_for: Callable[[Job], Plan],
        max_record_seconds: float = 120,
        run_in_background: Callable[[Callable[[], None]], None] = _in_thread,
        on_state_change: Callable[[State, Job], None] = lambda state, job: None,
        on_dictation: Callable[[str, int, float], None] = lambda text, words, seconds: None,
    ) -> None:
        """plan_for: how a recording's text is handled, asked when it starts (so settings and
        files changed meanwhile apply from the next one).

        on_dictation: called once each dictation is delivered, with its whole text, the number
        of words spoken (before any rewriting) and the seconds recorded.
        """
        self._recorder = recorder
        self._transcriber = transcriber
        self._feedback = feedback
        self._plan_for = plan_for
        self._max_record_seconds = max_record_seconds
        self._background = run_in_background
        self._on_state_change = on_state_change
        self._on_dictation = on_dictation
        self._job = NORMAL

        self._lock = threading.Lock()
        self._state = State.IDLE
        self._recording_id = 0
        self._max_timer: threading.Timer | None = None
        self._unsplit = np.zeros(0, dtype=np.float32)  # audio not yet queued as a phrase
        self._segments: queue.Queue[np.ndarray | None] = queue.Queue()
        self._worker_running = False
        self._plan: Plan  # the current recording's, set when it starts

    @property
    def state(self) -> State:
        return self._state

    @property
    def job(self) -> Job:
        """The current or last recording's."""
        return self._job

    def toggle(self, job: Job = NORMAL) -> None:
        """Start a recording for `job`, or stop the current one (whose job still applies)."""
        with self._lock:
            if self._state is State.IDLE:
                self._start_recording(job)
            elif self._state is State.RECORDING:
                self._stop_recording()
            else:
                log.info("Still transcribing; toggle ignored")

    def shutdown(self) -> None:
        if self._max_timer:
            self._max_timer.cancel()

    # The methods below are called with self._lock held.

    def _start_recording(self, job: Job) -> None:
        try:
            self._transcriber.check()
            plan = self._plan_for(job)
            self._recorder.start()
        except Exception:
            log.exception("Could not start recording")
            self._feedback.error()
            return

        self._job = job
        self._set_state(State.RECORDING)
        self._recording_id += 1
        self._feedback.start()
        # Load the model while the user speaks, so it is ready when they stop.
        self._background(self._preload)
        self._unsplit = np.zeros(0, dtype=np.float32)
        self._segments = queue.Queue()
        self._plan = plan
        if plan.by_phrase:
            self._background(lambda rid=self._recording_id: self._watch_for_pauses(rid))
        self._max_timer = self._timer(self._max_record_seconds, self._auto_stop, self._recording_id)

    def _stop_recording(self) -> None:
        if self._max_timer:
            self._max_timer.cancel()
        audio = np.concatenate([self._unsplit, self._recorder.stop()])
        self._unsplit = np.zeros(0, dtype=np.float32)
        self._feedback.stop()
        self._set_state(State.TRANSCRIBING)
        self._queue(audio)
        self._queue(None)  # end of this dictation

    def _poll_phrases(self) -> None:
        """Queue the next phrase if the speaker has paused since the last one."""
        self._unsplit = np.concatenate([self._unsplit, self._recorder.take()])
        end = find_phrase_end(self._unsplit)
        if end is not None:
            self._queue(self._unsplit[:end])
            self._unsplit = self._unsplit[end:]

    def _queue(self, segment: np.ndarray | None) -> None:
        self._segments.put(segment)
        if not self._worker_running:
            self._worker_running = True
            self._background(lambda q=self._segments, p=self._plan: self._transcribe_all(q, p))

    def _auto_stop(self, recording_id: int) -> None:
        with self._lock:
            if self._state is State.RECORDING and self._recording_id == recording_id:
                log.info("Maximum recording length reached")
                self._stop_recording()

    def _preload(self) -> None:
        try:
            self._transcriber.load()
        except Exception:
            log.exception("Could not load model")  # reported again when transcribing

    # The methods below run in background threads.

    def _watch_for_pauses(self, recording_id: int) -> None:
        while True:
            time.sleep(PAUSE_POLL_SECONDS)
            with self._lock:
                if self._state is not State.RECORDING or self._recording_id != recording_id:
                    return
                self._poll_phrases()

    def _transcribe_all(self, segments: queue.Queue[np.ndarray | None], plan: Plan) -> None:
        self._finish(self._hear_all(segments, plan), plan)

    def _hear_all(self, segments: queue.Queue[np.ndarray | None], plan: Plan) -> Heard:
        """Transcribe queued audio in order until the end-of-dictation marker, delivering each
        phrase as it comes if the plan says so."""
        heard = Heard(by_phrase=plan.by_phrase)
        held = np.zeros(0, dtype=np.float32)  # audio too faint to be sure of, so far
        while True:
            segment = segments.get()
            last = segment is None
            if last and held.size == 0:
                return heard
            heard.samples += 0 if last else segment.size
            try:
                audio = held if last else np.concatenate([held, segment])
                speech = prepare(audio, last)
                held = audio if speech is None else np.zeros(0, dtype=np.float32)
                if speech is not None:
                    self._hear_piece(speech, plan, heard)
            except Exception:
                log.exception("Transcription failed")
                heard.failed = True
            if last:
                return heard

    def _hear_piece(self, speech: np.ndarray, plan: Plan, heard: Heard) -> None:
        text = self._transcriber.transcribe(plan.hear(speech))
        if not text:
            return
        text = plan.steps.each_piece(text)
        if not text:
            return
        heard.texts.append(text)
        if heard.by_phrase and plan.deliver(text) is Delivered.COPIED:
            # Typing isn't possible: copy everything at the end instead, as each phrase
            # would replace the one before it on the clipboard.
            heard.by_phrase = False

    def _finish(self, heard: Heard, plan: Plan) -> None:
        """Rewrite the whole text if the plan says so, deliver it, and say how it went."""
        try:
            if not heard.texts:
                log.info("Nothing heard")
                self._feedback.error()
                return
            text, failed = " ".join(heard.texts), heard.failed
            words = len(text.split())  # spoken, before any rewriting
            if plan.steps.at_end:
                with self._lock:
                    self._set_state(State.REWRITING)
                try:
                    text = plan.steps.at_end(text)
                except Exception:
                    log.exception("Rewriting failed; delivering the text as it was")
                    failed = True
            if not heard.by_phrase:
                plan.deliver(text)
            self._on_dictation(text, words, heard.samples / SAMPLE_RATE)
            if failed:
                self._feedback.error()
            else:
                self._feedback.done()
        except Exception:
            log.exception("Output failed")
            self._feedback.error()
        finally:
            with self._lock:
                self._worker_running = False
                self._set_state(State.IDLE)

    def _set_state(self, state: State) -> None:
        self._state = state
        try:
            self._on_state_change(state, self._job)
        except Exception:
            log.exception("State listener failed")

    @staticmethod
    def _timer(seconds: float, fn: Callable[..., None], *args: object) -> threading.Timer:
        timer = threading.Timer(seconds, fn, args)
        timer.daemon = True
        timer.start()
        return timer
