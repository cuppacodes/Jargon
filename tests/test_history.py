from datetime import datetime

from jargon.history import KEEP, History


def test_off_by_default_and_keeps_nothing():
    h = History()
    h.add("hello")
    assert h.entries() == [] and h.latest() is None


def test_keeps_the_last_ten_newest_first():
    h = History(on=True)
    for n in range(KEEP + 3):
        h.add(f"dictation {n}", datetime(2026, 1, 1, 9, n))
    texts = [text for _, text in h.entries()]
    assert len(texts) == KEEP == 10
    assert texts[0] == "dictation 12" and texts[-1] == "dictation 3"
    assert h.latest() == "dictation 12"


def test_turning_off_forgets_everything():
    h = History(on=True)
    h.add("secret")
    h.turn(False)
    assert h.entries() == []
    h.turn(True)
    assert h.entries() == []


def test_recent_label_is_short():
    from jargon.ui import recent_label

    long = "word " * 30
    label = recent_label(datetime(2026, 1, 1, 9, 5), long)
    assert label.startswith("09:05  word word") and label.endswith("…")
    assert len(label) <= len("09:05  ") + 41
