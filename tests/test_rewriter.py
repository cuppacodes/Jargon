import pytest

from jargon import rewriter
from jargon.rewriter import clean


@pytest.mark.parametrize(
    ("said", "text"),
    [
        ("  Hello there.  ", "Hello there."),
        (
            'I have rewritten the directive as follows:\n\n"We ship on Thursday."',
            "We ship on Thursday.",
        ),
        ("Here is the email:\nHi Sam,\nSee you Friday.", "Hi Sam,\nSee you Friday."),
        ("Here is a thought: we ship.", "Here is a thought: we ship."),  # one line: kept
        (
            'I have rewritten your message to be more formal.\n\n"We ship on Thursday."',
            "We ship on Thursday.",
        ),
        ("I'm unable to make the meeting, sorry.", "I'm unable to make the meeting, sorry."),
    ],
)
def test_clean(said, text):
    assert clean(said) == text


def test_the_large_size_is_preferred(monkeypatch, tmp_path):
    monkeypatch.setattr(rewriter.cfg, "models_dir", lambda: tmp_path)
    assert rewriter.installed() is None
    for size in (rewriter.SMALL, rewriter.LARGE):
        for name in size.files:
            (size.folder() / name).parent.mkdir(parents=True, exist_ok=True)
            (size.folder() / name).write_text("x")
        assert rewriter.installed() is size


def test_rewriting_without_a_download_fails(monkeypatch, tmp_path):
    monkeypatch.setattr(rewriter.cfg, "models_dir", lambda: tmp_path)
    with pytest.raises(FileNotFoundError):
        rewriter.Rewriter().rewrite("Be formal.", "hi")


@pytest.mark.parametrize(
    "said",
    [
        "I cannot fulfill this request. I am unable to generate an email from this.",
        "I'm unable to rewrite this text.",
        "As an AI, I can't help with that.",
    ],
)
def test_a_refusal_is_a_failure(said):
    with pytest.raises(ValueError):
        clean(said)
