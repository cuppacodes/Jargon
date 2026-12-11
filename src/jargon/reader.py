"""Read aloud: its hotkey reads the selection (or the clipboard) in the chosen voice, and
stops when pressed again. A dictation pauses it; it carries on afterwards."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import numpy as np

from jargon.idle import Idle
from jargon.speaker import SAMPLE_RATE, Speaker
from jargon.stretch import Stretcher

log = logging.getLogger(__name__)

AHEAD_SECONDS = 8.0  # speech made ahead of what is heard; more waits until it's needed


class Player:
    """Plays audio as it is added. Pausing closes the sound stream (the microphone may need
    the sound system restarted, see audio.rescan); resuming opens a new one."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pieces: list[np.ndarray] = []
        self._stream = None
        self.played = threading.Event()  # everything added so far has been heard

    def add(self, audio: np.ndarray) -> None:
        with self._lock:
            self._pieces.append(audio)
            self.played.clear()

    def ahead(self) -> float:
        with self._lock:
            return sum(len(p) for p in self._pieces) / SAMPLE_RATE

    def play(self) -> None:
        import sounddevice as sd

        with self._lock:
            if self._stream is None:
                self._stream = sd.OutputStream(
                    samplerate=SAMPLE_RATE, channels=1, dtype="float32", callback=self._fill
                )
                self._stream.start()

    def pause(self) -> None:
        with self._lock:
            stream, self._stream = self._stream, None
        if stream is not None:
            stream.abort()
            stream.close()

    def _fill(self, out: np.ndarray, frames: int, _time: object, _status: object) -> None:
        out.fill(0)
        filled = 0
        with self._lock:
            while filled < frames and self._pieces:
                piece = self._pieces[0]
                take = min(len(piece), frames - filled)
                out[filled : filled + take, 0] = piece[:take]
                filled += take
                if take == len(piece):
                    self._pieces.pop(0)
                else:
                    self._pieces[0] = piece[take:]
            if not self._pieces:
                self.played.set()


class Reader:
    """One reading at a time; `toggle` starts or stops it."""

    def __init__(
        self,
        load: Callable[[], Speaker],
        idle_seconds: float,
        on_change: Callable[[bool], None] = lambda reading: None,
    ) -> None:
        self._model = Idle("read-aloud model", lambda _: load(), idle_seconds)
        self._on_change = on_change
        self._lock = threading.Lock()
        self._stop: threading.Event | None = None  # set to stop the reading under way
        self._player: Player | None = None
        self._dictating = False

    @property
    def reading(self) -> bool:
        return self._stop is not None

    def toggle(self, text: Callable[[], str], voice: str, speed: float = 1.0) -> bool:
        """Stop the reading under way, or read `text()` aloud at `speed` (fixed for this
        reading). False if there is nothing to read."""
        with self._lock:
            if self._stop is not None:
                self._stop.set()
                return True
        words = text().strip()
        if not words:
            return False
        stop, player = threading.Event(), Player()
        with self._lock:
            if self._stop is not None:  # another started meanwhile
                return True
            self._stop, self._player = stop, player
        self._on_change(True)
        reading = (words, voice, Stretcher(speed), stop, player)
        threading.Thread(target=self._read, args=reading, daemon=True).start()
        return True

    def stop(self) -> None:
        """Stop reading, and go quiet at once."""
        with self._lock:
            stop, player = self._stop, self._player
        if stop:
            stop.set()
        if player:
            player.pause()

    def unload(self) -> None:
        self.stop()
        self._model.unload()

    def pause(self) -> None:
        """A dictation is starting: go quiet (before the microphone opens)."""
        with self._lock:
            self._dictating = True
            player = self._player
        if player:
            player.pause()

    def resume(self) -> None:
        """The dictation is over: carry on where the reading was."""
        with self._lock:
            self._dictating = False
            player = self._player
        if player:
            player.play()

    def _read(
        self, text: str, voice: str, stretch: Stretcher, stop: threading.Event, player: Player
    ) -> None:
        def speak(speaker: Speaker) -> None:
            self._speak(speaker, text, voice, stretch, stop, player)

        try:
            self._model.use(None, speak)
        except Exception:
            log.exception("Could not read aloud")
        finally:
            player.pause()
            with self._lock:
                self._stop = self._player = None
            self._on_change(False)

    def _speak(
        self,
        speaker: Speaker,
        text: str,
        voice: str,
        stretch: Stretcher,
        stop: threading.Event,
        player: Player,
    ) -> None:
        for audio in speaker.speak(text, voice, stop):
            if len(piece := stretch.add(audio)):
                player.add(piece)
            self._play_unless_dictating(player)
            while not stop.is_set() and (self._dictating or player.ahead() > AHEAD_SECONDS):
                stop.wait(0.1)
        if len(rest := stretch.finish()) and not stop.is_set():
            player.add(rest)
        while not stop.is_set() and not player.played.wait(0.1):
            pass

    def _play_unless_dictating(self, player: Player) -> None:
        with self._lock:
            if not self._dictating:
                player.play()
