from dataclasses import replace

import numpy as np
import pytest

from jargon.daemon import Daemon, Plan, State
from jargon.output import Delivered
from jargon.pipeline import Steps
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
    """A daemon whose background work is queued, so tests control when it runs.

    Each recording follows self.plan (typed, as it is, at the end), or steps_for(job) on it."""

    def __init__(
        self, recorder=None, transcriber=None, phrase_mode=False, steps_for=None, **options
    ):
        self.recorder = recorder or FakeRecorder()
        self.transcriber = transcriber or FakeTranscriber()
        self.feedback = FakeFeedback()
        self.typed = []
        self.pending = []
        self.plan = Plan(self.typed.append, by_phrase=phrase_mode)

        def plan_for(job):
            return replace(self.plan, steps=steps_for(job)) if steps_for else self.plan

        self.daemon = Daemon(
            self.recorder,
            self.transcriber,
            self.feedback,
            options.pop("plan_for", plan_for),
            max_record_seconds=3600,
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
    h.daemon._on_state_change = lambda state, job: seen.append(state)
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
    h.plan = Plan(h.typed.append)
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["first phrase"]  # one transcription of the whole recording


def test_switching_phrase_mode_off_mid_recording_does_not_repeat_text():
    h = phrase_harness()
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.plan = Plan(h.typed.append)
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["first phrase", "second phrase"]


def test_switching_phrase_mode_off_between_phrases_does_not_repeat_text():
    h = phrase_harness()
    transcribe = h.transcriber.transcribe

    def switch_off_after_first(audio):
        text = transcribe(audio)
        if h.transcriber.calls == 2:  # the first phrase is already typed
            h.plan = Plan(h.typed.append)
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
    h.plan = Plan(copied.append)
    h.daemon.toggle()
    h.run_background()
    assert (h.typed, copied) == (["first phrase", "second phrase"], [])


def test_phrases_are_copied_together_when_typing_is_not_possible():
    h, clipboard = phrase_harness(), []
    h.plan = Plan(lambda text: clipboard.append(text) or Delivered.COPIED, by_phrase=True)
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
    h = Harness(on_dictation=lambda *dictation: reported.append(dictation))
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert reported == [("hello world", 2, len(SPEECH) / SAMPLE_RATE)]


def test_phrases_are_reported_as_one_dictation():
    reported = []
    h = phrase_harness(on_dictation=lambda text, words, seconds: reported.append(text))
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert reported == ["first phrase second phrase"]


def test_a_plan_is_made_for_each_recording():
    made = []

    def steps(job):
        made.append(len(made))
        n = len(made)
        return Steps(lambda text: f"{text} ({n})")

    h = Harness(steps_for=steps)
    for _ in range(2):
        h.daemon.toggle()
        h.daemon.toggle()
        h.run_background()
    assert h.typed == ["hello world (1)", "hello world (2)"]


def test_steps_apply_to_each_phrase():
    h = phrase_harness(steps_for=lambda job: Steps(str.upper))
    h.daemon.toggle()
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["FIRST PHRASE", "SECOND PHRASE"]


def test_no_plan_means_no_recording():
    def broken(job):
        raise ValueError("bad")

    h = Harness(plan_for=broken)
    h.daemon.toggle()
    assert h.daemon.state is State.IDLE and not h.recorder.recording
    assert h.feedback.events == ["error"]


def test_the_plan_is_kept_until_the_recording_ends():
    from jargon.daemon import NOTE

    jobs = []
    h = phrase_harness(steps_for=lambda job: jobs.append(job) or Steps())
    h.daemon.toggle(NOTE)
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()  # any toggle stops it; the plan from the start applies
    h.run_background()
    assert jobs == [NOTE] and h.typed == ["first phrase", "second phrase"]


def test_the_recordings_style_is_known_while_recording():
    from jargon.daemon import Job

    seen = []
    h = Harness()
    h.daemon._on_state_change = lambda state, job: seen.append((state.value, job.style))
    h.daemon.toggle(Job(style="email"))
    h.daemon.toggle(Job(style="other"))  # stopping keeps the recording's style
    assert seen[:2] == [("recording", "email"), ("transcribing", "email")]


def test_rule_styles_still_type_phrase_by_phrase():
    from jargon.daemon import Job
    from jargon.styles import Style

    h = phrase_harness(steps_for=lambda job: Steps(Style(capitalise=True, full_stop=True).apply))
    h.daemon.toggle(Job(style="tidy"))
    h.daemon._poll_phrases()
    h.daemon._poll_phrases()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["First phrase.", "Second phrase."]


def test_the_end_step_gets_the_whole_text_once():
    rewrites, states = [], []
    h = phrase_harness()
    at_end = lambda text: rewrites.append(text) or text.upper()  # noqa: E731
    h.plan = Plan(h.typed.append, Steps(at_end=at_end))
    h.daemon._on_state_change = lambda state, job: states.append(state.value)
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

    h = Harness()
    h.plan = Plan(h.typed.append, Steps(at_end=broken))
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert h.typed == ["hello world"] and h.feedback.events[-1] == "error"


def test_the_model_hears_what_the_plan_lets_through(h):
    heard = []
    h.plan = replace(h.plan, hear=lambda audio: heard.append(len(audio)) or audio * 0)
    h.transcriber.transcribe = lambda audio: "" if not audio.any() else "someone else"
    h.daemon.toggle()
    h.daemon.toggle()
    h.run_background()
    assert heard and h.typed == []
