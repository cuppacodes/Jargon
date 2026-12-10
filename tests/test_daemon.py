import numpy as np
import pytest

from jargon.daemon import Daemon, State
from jargon.trim import SAMPLE_RATE

SPEECH = (0.5 * np.sin(np.arange(SAMPLE_RATE) / 5)).astype(np.float32)
SILENCE = np.zeros(SAMPLE_RATE, dtype=np.float32)


class FakeRecorder:
    """Plays back `audio` at stop(); `live` chunks are handed out one per take()."""

    def __init__(self, audio=SPEECH, fail=False, live=()):
        self.audio, self.fail, self.recording = audio, fail, False
        self.live = list(live)

    def start(self):
        if self.fail:
            raise OSError("no microphone")
        self.recording = True

    def take(self):
        return self.live.pop(0) if self.live else np.zeros(0, dtype=np.float32)

    def stop(self):
        self.recording = False
        return self.audio


class FakeTranscriber:
    def __init__(self, text="hello world", missing=False):
        self.text, self.missing, self.loaded = text, missing, False
        self.calls = 0

    def check(self):
        if self.missing:
            raise RuntimeError("model missing")

    def load(self):
        self.loaded = True

    def unload(self):
        self.loaded = False

    def transcribe(self, audio):
        self.calls += 1
        return self.text if isinstance(self.text, str) else self.text[self.calls - 1]


class FakeFeedback:
    def __init__(self):
        self.events = []

    def start(self):
        self.events.append("start")

    def stop(self):
        self.events.append("stop")

    def done(self):
        self.events.append("done")

    def error(self):
        self.events.append("error")


class Harness:
    """A daemon whose background work is queued, so tests control when it runs."""

    def __init__(self, recorder=None, transcriber=None, **options):
        self.recorder = recorder or FakeRecorder()
        self.transcriber = transcriber or FakeTranscriber()
        self.feedback = FakeFeedback()
        self.typed = []
        self.pending = []
        self.daemon = Daemon(
            self.recorder,
            self.transcriber,
            self.typed.append,
            self.feedback,
            max_record_seconds=3600,
            idle_unload_seconds=0,
            run_in_background=self.pending.append,
            **options,
        )

    def run_background(self):
        while self.pending:
            self.pending.pop(0)()


@pytest.fixture
def h():
    harness = Harness()
    yield harness
    harness.daemon.shutdown()


def test_full_dictation_cycle(h):
    h.daemon.toggle()
    assert h.daemon.state is State.RECORDING
    assert h.recorder.recording

    h.daemon.toggle()
    assert h.daemon.state is State.TRANSCRIBING
    h.run_background()

    assert h.daemon.state is State.IDLE
    assert h.typed == ["hello world"]
    assert h.feedback.events == ["start", "stop", "done"]


def test_model_preloads_while_recording(h):
    h.daemon.toggle()
    h.run_background()
    assert h.transcriber.loaded


def test_toggle_ignored_while_transcribing(h):
    h.daemon.toggle()
    h.daemon.toggle()
    h.daemon.toggle()  # ignored
    assert h.daemon.state is State.TRANSCRIBING
    assert not h.recorder.recording


def test_silence_produces_no_output_and_error_tone():
    h = Harness(recorder=FakeRecorder(audio=SILENCE))
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == []
    assert h.feedback.events[-1] == "error"
    assert h.daemon.state is State.IDLE


def test_missing_model_refuses_to_record():
    h = Harness(transcriber=FakeTranscriber(missing=True))
    h.daemon.toggle()
    assert h.daemon.state is State.IDLE
    assert h.feedback.events == ["error"]


def test_microphone_failure_keeps_daemon_alive():
    h = Harness(recorder=FakeRecorder(fail=True))
    h.daemon.toggle()
    assert h.daemon.state is State.IDLE
    assert h.feedback.events == ["error"]


def test_empty_transcript_outputs_nothing():
    h = Harness(transcriber=FakeTranscriber(text=""))
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == []


def test_auto_stop_after_max_length(h):
    h.daemon.toggle()
    h.daemon._auto_stop(recording_id=1)
    assert h.daemon.state is State.TRANSCRIBING


def test_stale_auto_stop_does_not_end_a_new_recording(h):
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    h.daemon.toggle()  # second recording
    h.daemon._auto_stop(recording_id=1)  # timer left over from the first
    assert h.daemon.state is State.RECORDING


def test_state_changes_are_reported():
    seen = []
    h = Harness()
    h.daemon._on_state_change = seen.append
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert seen == [State.RECORDING, State.TRANSCRIBING, State.IDLE]


PAUSE = np.zeros(SAMPLE_RATE, dtype=np.float32)


def phrase_harness(**options):
    recorder = FakeRecorder(audio=np.concatenate([SPEECH, PAUSE]), live=[SPEECH, PAUSE])
    transcriber = FakeTranscriber(text=["first phrase", "second phrase"])
    return Harness(recorder, transcriber, phrase_mode=True, **options)


def test_phrase_mode_outputs_each_phrase_while_recording():
    h = phrase_harness()
    h.daemon.toggle()
    h.daemon._poll_phrases()  # speech so far, no pause yet
    h.daemon._poll_phrases()  # a pause: the first phrase is queued
    assert h.transcriber.calls == 0  # queued, not yet transcribed
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["first phrase", "second phrase"]
    assert h.feedback.events[-1] == "done"
    assert h.daemon.state is State.IDLE


def test_transcription_error_still_outputs_other_phrases():
    h = phrase_harness()

    def flaky(audio):
        h.transcriber.calls += 1
        if h.transcriber.calls == 1:
            raise RuntimeError("boom")
        return "second phrase"

    h.transcriber.transcribe = flaky
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["second phrase"]
    assert h.feedback.events[-1] == "error"
    assert h.daemon.state is State.IDLE


def test_phrase_mode_can_be_switched_on_for_the_next_recording():
    h = phrase_harness()
    h.daemon.set_output(h.typed.append, phrase_mode=False)
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["first phrase"]  # one transcription of the whole recording


def test_switching_phrase_mode_off_mid_recording_does_not_repeat_text():
    h = phrase_harness()
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.set_output(h.typed.append, phrase_mode=False)
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["first phrase", "second phrase"]


def test_switching_phrase_mode_off_between_phrases_does_not_repeat_text():
    h = phrase_harness()
    transcribe = h.transcriber.transcribe

    def switch_off_after_first(audio):
        text = transcribe(audio)
        if h.transcriber.calls == 2:  # the first phrase is already typed
            h.daemon.set_output(h.typed.append, phrase_mode=False)
        return text

    h.transcriber.transcribe = switch_off_after_first
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["first phrase", "second phrase"]


def test_switching_to_the_clipboard_mid_recording_waits_for_the_next_one():
    h, copied = phrase_harness(), []
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.set_output(copied.append, phrase_mode=False)
    h.daemon.toggle()
    h.run_background()
    assert (h.typed, copied) == (["first phrase", "second phrase"], [])


def test_phrases_are_copied_together_when_typing_is_not_possible():
    h, clipboard = phrase_harness(), []
    h.daemon.set_output(lambda text: clipboard.append(text) or "copied", phrase_mode=True)
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert clipboard[-1] == "first phrase second phrase"


def test_a_faint_piece_is_carried_into_the_next_one():
    rng = np.random.default_rng(0)
    faint = (0.0004 * np.sin(np.arange(2 * SAMPLE_RATE) / 5)).astype(np.float32)
    faint += rng.normal(0, 0.0002, faint.size).astype(np.float32)
    heard = []
    h = Harness(recorder=FakeRecorder(audio=faint))
    h.transcriber.transcribe = lambda audio: heard.append(audio.size) or "far away"
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert heard == [faint.size]
    assert h.typed == ["far away"]


def test_each_dictation_is_reported_once_whole():
    reported = []
    h = Harness(on_dictation=reported.append)
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert reported == ["hello world"]


def test_phrases_are_reported_as_one_dictation():
    reported = []
    h = phrase_harness(on_dictation=reported.append)
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert reported == ["first phrase second phrase"]


def test_text_steps_are_made_fresh_for_each_recording():
    made = []

    def steps(job):
        made.append(len(made))
        n = len(made)
        return lambda text: f"{text} ({n})"

    h = Harness(text_steps=steps)
    for _ in range(2):
        h.daemon.toggle()
        h.daemon.toggle()
        h.run_background()
    assert h.typed == ["hello world (1)", "hello world (2)"]


def test_text_steps_apply_to_each_phrase():
    h = phrase_harness(text_steps=lambda job: str.upper)
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["FIRST PHRASE", "SECOND PHRASE"]


def test_a_broken_vocabulary_file_gives_plain_text():
    def broken(job):
        raise ValueError("bad file")

    h = Harness(text_steps=broken)
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["hello world"]


def test_a_note_dictation_goes_to_a_new_note_once():
    from jargon.daemon import NOTE

    notes = []
    h = phrase_harness(save_note=lambda text: notes.append(text) or "note")
    h.daemon.toggle(NOTE)
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()  # any toggle stops it; the job from the start applies
    h.run_background()
    assert notes == ["first phrase second phrase"] and h.typed == []
    assert h.feedback.events[-1] == "done"


def test_text_steps_know_the_job():
    from jargon.daemon import NOTE

    jobs = []
    h = Harness(text_steps=lambda job: jobs.append(job) or (lambda text: text), save_note=print)
    h.daemon.toggle(NOTE)
    h.daemon.toggle()
    assert jobs == [NOTE]


def test_the_recordings_style_is_known_while_recording():
    from jargon.daemon import Job

    seen = []
    h = Harness()
    h.daemon._on_state_change = lambda state: seen.append((state.value, h.daemon.job.style))
    h.daemon.toggle(Job(style="email"))
    h.daemon.toggle(Job(style="other"))  # stopping keeps the recording's style
    assert seen[:2] == [("recording", "email"), ("transcribing", "email")]


def test_rule_styles_still_type_phrase_by_phrase():
    from jargon.daemon import Job
    from jargon.styles import Style

    h = phrase_harness(text_steps=lambda job: Style(capitalise=True, full_stop=True).apply)
    h.daemon.toggle(Job(style="tidy"))
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["First phrase.", "Second phrase."]


def _rewriting(finish):
    def steps(job):
        f = lambda text: text  # noqa: E731
        f.finish = finish
        return f

    return steps


def test_an_instruction_rewrites_the_whole_text_once_even_in_phrase_mode():
    rewrites, states = [], []
    h = phrase_harness(text_steps=_rewriting(lambda text: rewrites.append(text) or text.upper()))
    h.daemon._on_state_change = lambda state: states.append(state.value)
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert rewrites == ["first phrase second phrase"]
    assert h.typed == ["FIRST PHRASE SECOND PHRASE"]
    assert states[-2:] == ["rewriting", "idle"]


def test_a_failed_rewrite_delivers_the_text_and_plays_the_error_sound():
    def broken(text):
        raise TimeoutError

    h = Harness(text_steps=_rewriting(broken))
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["hello world"] and h.feedback.events[-1] == "error"
