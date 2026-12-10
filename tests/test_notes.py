from datetime import datetime
from pathlib import Path

from jargon import notes


def test_default_folder_is_in_documents():
    assert notes.folder("") == Path.home() / "Documents" / "Jargon Notes"
    assert notes.folder("~/Notes") == Path.home() / "Notes"


def test_save_makes_the_folder_and_a_dated_note(tmp_path):
    when = datetime(2026, 12, 10, 9, 41, 5)
    where = tmp_path / "Jargon Notes"
    first = notes.save("  Buy milk.  ", where, when)
    assert first == where / "2026-12-10 09-41-05.md"
    assert first.read_text() == "Buy milk.\n"
    second = notes.save("And bread.", where, when)  # same second: a new file, not overwritten
    assert second.name == "2026-12-10 09-41-05 (2).md"
    assert first.read_text() == "Buy milk.\n"
