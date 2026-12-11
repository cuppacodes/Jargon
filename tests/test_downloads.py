"""Downloads from GitHub releases are checked against the SHA-256 Jargon expects."""

import hashlib
import io
import urllib.request

import pytest

from jargon import downloads


def serve(monkeypatch, files):
    """Answer urlopen from `files` (name -> bytes); keep the URLs asked for."""
    asked = []

    def urlopen(url, timeout):
        asked.append(url)
        return io.BytesIO(files[url.rsplit("/", 1)[1]])

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return asked


def release(files):
    return downloads.Download(
        "test",
        "test model",
        "someone/Jargon",
        "models-1",
        tuple(files),
        "test-model",
        sha256=tuple(hashlib.sha256(data).hexdigest() for data in files.values()),
    )


def test_release_files_are_fetched_and_checked(monkeypatch):
    files = {"a.onnx": b"weights", "b.json": b"{}"}
    asked = serve(monkeypatch, files)
    model = release(files)
    model.fetch()
    assert model.installed()
    assert (model.folder() / "a.onnx").read_bytes() == b"weights"
    assert asked == [
        "https://github.com/someone/Jargon/releases/download/models-1/a.onnx",
        "https://github.com/someone/Jargon/releases/download/models-1/b.json",
    ]
    model.fetch()  # already there and right: nothing fetched again
    assert len(asked) == 2


def test_a_changed_file_is_refused(monkeypatch):
    model = release({"a.onnx": b"weights"})
    serve(monkeypatch, {"a.onnx": b"something else"})
    with pytest.raises(OSError, match="not the file Jargon expects"):
        model.fetch()
    assert list(model.folder().iterdir()) == []


def test_the_read_aloud_model_comes_from_a_release():
    model = downloads.READER
    assert model.repo == "cuppacodes/Jargon" and len(model.sha256) == len(model.files)
