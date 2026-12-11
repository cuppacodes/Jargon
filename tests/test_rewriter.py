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


def test_the_large_size_is_preferred():
    assert rewriter.installed() is None
    for size in (rewriter.SMALL, rewriter.LARGE):
        for name in size.files:
            (size.folder() / name).parent.mkdir(parents=True, exist_ok=True)
            (size.folder() / name).write_text("x")
        assert rewriter.installed() is size
    assert rewriter.installed(faster=True) is rewriter.SMALL


def test_the_faster_size_is_used_only_when_it_is_there():
    for name in rewriter.LARGE.files:
        (rewriter.LARGE.folder() / name).parent.mkdir(parents=True, exist_ok=True)
        (rewriter.LARGE.folder() / name).write_text("x")
    assert rewriter.installed(faster=True) is rewriter.LARGE


def test_rewriting_without_a_download_fails():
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


def test_placeholders_are_left_out():
    email = "Hi [Recipient's Name],\n\nShall we meet on Thursday?\n\nBest regards,\n[Your Name]"
    assert clean(email) == "Hi,\n\nShall we meet on Thursday?\n\nBest regards,"


def test_only_the_large_rewriter_is_shown_examples():
    assert all(a in rewriter.opening(examples=True) for _, _, a in rewriter.EXAMPLES)
    assert rewriter.EXAMPLES[0][2] not in rewriter.opening(examples=False)
    assert rewriter.opening(False).startswith("<|im_start|>system\n" + rewriter.SYSTEM)


def test_the_request_names_the_instruction_and_the_text():
    asked = rewriter.request("Make it formal.", "hi there")
    assert "Instruction: Make it formal.\n\nText:\nhi there" in asked
    assert asked.endswith("<|im_start|>assistant\n<think>\n\n</think>\n\n")  # thinking off
