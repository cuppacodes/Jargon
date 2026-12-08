"""The dictation state machine: idle -> recording -> transcribing -> idle."""

from __future__ import annotations

import enum
import logging
import threading
from collections.abc import Callable
from typing import Protocol

import numpy as np

from jargon.output import Output
from jargon.trim import trim_silence

log = logging.getLogger(__name__)


class Recorder(Protocol):
    def start(self) -> None: ...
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


class State(enum.Enum):
    IDLE = "idle"
    RECORDING = "recording"
    TRANSCRIBING = "transcribing"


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
    ) -> None:
        self._recorder = recorder
        self._transcriber = transcriber
        self._output = output
        self._feedback = feedback
        self._max_record_seconds = max_record_seconds
        self._idle_unload_seconds = idle_unload_seconds
        self._background = run_in_background
        self._on_state_change = on_state_change

        self._lock = threading.Lock()
        self._state = State.IDLE
        self._recording_id = 0
        self._max_timer: threading.Timer | None = None
        self._idle_timer: threading.Timer | None = None

    @property
    def state(self) -> State:
        return self._state

    def toggle(self) -> None:
        with self._lock:
            if self._state is State.IDLE:
                self._start_recording()
            elif self._state is State.RECORDING:
                self._stop_recording()
            else:
                log.info("Still transcribing; toggle ignored")

    def shutdown(self) -> None:
        for timer in (self._max_timer, self._idle_timer):
            if timer:
                timer.cancel()

    # The methods below are called with self._lock held.

    def _start_recording(self) -> None:
        try:
            self._transcriber.check()
            self._recorder.start()
        except Exception:
            log.exception("Could not start recording")
            self._feedback.error()
            return

        self._set_state(State.RECORDING)
        self._recording_id += 1
        self._feedback.start()
        if self._idle_timer:
            self._idle_timer.cancel()
        # Load the model while the user speaks, so it is ready when they stop.
        self._background(self._preload)
        self._max_timer = self._timer(self._max_record_seconds, self._auto_stop, self._recording_id)

    def _stop_recording(self) -> None:
        if self._max_timer:
            self._max_timer.cancel()
        audio = self._recorder.stop()
        self._feedback.stop()
        self._set_state(State.TRANSCRIBING)
        self._background(lambda: self._finish(audio))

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

    def _finish(self, audio: np.ndarray) -> None:
        try:
            speech = trim_silence(audio)
            if speech is None:
                log.info("Nothing heard")
                self._feedback.error()
                return
            text = self._transcriber.transcribe(speech)
            if text:
                self._output(text)
                self._feedback.done()
        except Exception:
            log.exception("Transcription failed")
            self._feedback.error()
        finally:
            with self._lock:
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
