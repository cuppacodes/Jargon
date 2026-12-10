"""The dictation state machine: idle -> recording -> transcribing -> idle."""

from __future__ import annotations

import enum
import logging
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from jargon.output import Output
from jargon.trim import find_phrase_end, prepare

log = logging.getLogger(__name__)

PAUSE_POLL_SECONDS = 0.2


class Recorder(Protocol):
    def start(self) -> None: ...
    def take(self) -> np.ndarray: ...
    def stop(self) -> np.ndarray: ...


class Transcriber(Protocol):
    def check(self) -> None: ...
    def load(self) -> None: ...
    def unload(self) -> None: ...
    def transcribe(self, audio: np.ndarray) -> str: ...


class Feedback(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def done(self) -> None: ...
    def error(self) -> None: ...


@dataclass(frozen=True)
class Job:
    """What a recording is for, fixed when it starts.

    destination: "normal" (clipboard or typing, as set in the menu) or "note" (a new note file).
    style: the name of the style in styles.toml.
    """

    destination: str = "normal"
    style: str = "default"


NORMAL, NOTE = Job(), Job(destination="note")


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
        output: Output,
        feedback: Feedback,
        max_record_seconds: float = 120,
        idle_unload_seconds: float = 600,
        run_in_background: Callable[[Callable[[], None]], None] = _in_thread,
        on_state_change: Callable[[State], None] = lambda state: None,
        phrase_mode: bool = False,
        on_dictation: Callable[[str], None] = lambda text: None,
        text_steps: Callable[[Job], Callable[[str], str]] = lambda job: lambda text: text,
        save_note: Output | None = None,
    ) -> None:
        """phrase_mode: transcribe and output each phrase when the speaker pauses.

        on_dictation: called with the whole text of each dictation, once it is delivered.
        text_steps: makes, when a recording starts, what to do to its text (e.g. vocabulary).
        save_note: delivers a note dictation (to a new file); without it, notes go to output.
        """
        self._recorder = recorder
        self._transcriber = transcriber
        self._output = output
        self._feedback = feedback
        self._max_record_seconds = max_record_seconds
        self._idle_unload_seconds = idle_unload_seconds
        self._background = run_in_background
        self._on_state_change = on_state_change
        self.job = NORMAL  # the current or last recording's job
        self._phrase_mode = phrase_mode
        self._on_dictation = on_dictation
        self._text_steps = text_steps
        self._save_note = save_note

        self._lock = threading.Lock()
        self._state = State.IDLE
        self._recording_id = 0
        self._max_timer: threading.Timer | None = None
        self._idle_timer: threading.Timer | None = None
        self._unsplit = np.zeros(0, dtype=np.float32)  # audio not yet queued as a phrase
        self._segments: queue.Queue[np.ndarray | None] = queue.Queue()
        self._worker_running = False
        # Fixed for the length of a recording: where the text goes, and what is done to it.
        self._recording_output = (output, phrase_mode, lambda text: text)

    @property
    def state(self) -> State:
        return self._state

    def toggle(self, job: Job = NORMAL) -> None:
        """Start a recording for `job`, or stop the current one (whose job still applies)."""
        with self._lock:
            if self._state is State.IDLE:
                self._start_recording(job)
            elif self._state is State.RECORDING:
                self._stop_recording()
            else:
                log.info("Still transcribing; toggle ignored")

    def set_output(self, output: Output, phrase_mode: bool) -> None:
        """Takes effect from the next recording."""
        with self._lock:
            self._output, self._phrase_mode = output, phrase_mode

    def shutdown(self) -> None:
        for timer in (self._max_timer, self._idle_timer):
            if timer:
                timer.cancel()

    # The methods below are called with self._lock held.

    def _start_recording(self, job: Job) -> None:
        try:
            self._transcriber.check()
            self._recorder.start()
        except Exception:
            log.exception("Could not start recording")
            self._feedback.error()
            return

        self.job = job
        self._set_state(State.RECORDING)
        self._recording_id += 1
        self._feedback.start()
        if self._idle_timer:
            self._idle_timer.cancel()
        # Load the model while the user speaks, so it is ready when they stop.
        self._background(self._preload)
        self._unsplit = np.zeros(0, dtype=np.float32)
        self._segments = queue.Queue()
        try:
            steps = self._text_steps(job)
        except Exception:
            log.exception("Could not read the vocabulary or styles; using plain text")
            steps = lambda text: text  # noqa: E731
        if job.destination == "note" and self._save_note:
            self._recording_output = (self._save_note, False, steps)  # a note is written once
        else:
            self._recording_output = (self._output, self._phrase_mode, steps)
        if self._recording_output[1]:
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
            output, by_phrase, steps = self._recording_output
            self._background(
                lambda q=self._segments: self._transcribe_all(q, output, by_phrase, steps)
            )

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

    def _transcribe_all(
        self,
        segments: queue.Queue[np.ndarray | None],
        output: Output,
        by_phrase: bool,
        steps: Callable[[str], str] = lambda text: text,
    ) -> None:
        """Transcribe queued audio in order until the end-of-dictation marker.

        If `steps` has a `finish` (a style's instruction for the rewriter), the whole text goes
        through it once at the end, so phrases are not delivered one by one.
        """
        finish: Callable[[str], str] | None = getattr(steps, "finish", None)
        by_phrase = by_phrase and finish is None
        texts: list[str] = []
        failed = False
        held = np.zeros(0, dtype=np.float32)  # audio too faint to be sure of, so far
        while True:
            segment = segments.get()
            last = segment is None
            if last and held.size == 0:
                break
            try:
                audio = held if last else np.concatenate([held, segment])
                speech = prepare(audio, last)
                held = audio if speech is None else np.zeros(0, dtype=np.float32)
                text = self._transcriber.transcribe(speech) if speech is not None else ""
                text = steps(text) if text else text
                if text:
                    texts.append(text)
                    if by_phrase and output(text) == "copied":
                        # Typing isn't possible: copy everything at the end instead, as each
                        # phrase would replace the one before it on the clipboard.
                        by_phrase = False
            except Exception:
                log.exception("Transcription failed")
                failed = True
            if last:
                break
        if texts and finish:
            with self._lock:
                self._set_state(State.REWRITING)
            try:
                texts = [finish(" ".join(texts))]
            except Exception:
                log.exception("Rewriting failed; delivering the text as it was")
                failed = True
        try:
            if texts and not by_phrase:
                output(" ".join(texts))
            if texts:
                self._on_dictation(" ".join(texts))
            if failed or not texts:
                if not texts:
                    log.info("Nothing heard")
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
                if self._idle_unload_seconds > 0:
                    self._idle_timer = self._timer(
                        self._idle_unload_seconds, self._transcriber.unload
                    )

    def _set_state(self, state: State) -> None:
        self._state = state
        try:
            self._on_state_change(state)
        except Exception:
            log.exception("State listener failed")

    @staticmethod
    def _timer(seconds: float, fn: Callable[..., None], *args: object) -> threading.Timer:
        timer = threading.Timer(seconds, fn, args)
        timer.daemon = True
        timer.start()
        return timer
