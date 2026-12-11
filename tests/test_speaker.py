"""Splitting text for the read-aloud model, which was trained on single sentences."""

from jargon import speaker
from jargon.speaker import pieces


def words(text):
    return len(text.split())


def test_sentences_are_joined_up_to_the_limit(monkeypatch):
    monkeypatch.setattr(speaker, "MAX_TOKENS", 6)
    assert pieces("One two. Three four. Five six seven eight.", words) == [
        "One two. Three four.",
        "Five six seven eight.",
    ]


def test_a_long_sentence_is_split_at_commas(monkeypatch):
    monkeypatch.setattr(speaker, "MAX_TOKENS", 4)
    assert pieces("one two three, four five six; seven", words) == [
        "One two three.",
        "Four five six; seven.",  # clauses are joined up to the limit again
    ]


def test_each_piece_is_tidied_as_the_model_expects():
    assert pieces("  hello\n there  ", words) == ["Hello there."]
    assert pieces("‘quoted’ text,", words) == ["'quoted' text."]
    assert pieces('He said "stop."  Then left', words) == ['He said "stop." Then left.']
    assert pieces("...", words) == []
