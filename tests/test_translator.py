import json
import struct

import numpy as np

from jargon import translator


class Words:
    """A stand-in tokenizer: one id per word."""

    def __init__(self):
        self.words = []

    def encode(self, text, add_special_tokens=False):
        class Out:
            ids = []

        out = Out()
        for w in text.split():
            if w not in self.words:
                self.words.append(w)
            out.ids = [*out.ids, self.words.index(w)]
        return out

    def decode(self, ids):
        return " ".join(self.words[i].upper() for i in ids)


class Echo:
    def translate(self, ids, source, target):
        assert source == "en"
        return ids


def test_lines_and_bullets_are_kept(monkeypatch):
    monkeypatch.setattr(translator._Model, "load", lambda: translator._Model(Echo(), Words()))
    t = translator.Translator(idle_seconds=0)
    assert t.translate("- buy milk.", "fr") == "- BUY MILK."
    assert t.translate("a b\n\nc", "fr") == "A B\n\nC"


def test_long_lines_are_read_in_pieces_of_whole_sentences(monkeypatch):
    model = translator._Model(Echo(), Words())
    monkeypatch.setattr(translator, "CHUNK_TOKENS", 5)
    pieces = model.pieces("one two three. four five six. seven.")
    assert [len(p) for p in pieces] == [3, 4]


def test_safetensors_are_read_as_float32(tmp_path):
    data = np.arange(6, dtype=np.float16).tobytes()
    header = json.dumps({"x": {"dtype": "F16", "shape": [2, 3], "data_offsets": [0, len(data)]}})
    path = tmp_path / "m.safetensors"
    path.write_bytes(struct.pack("<Q", len(header)) + header.encode() + data)
    x = translator._read_safetensors(path)["x"]
    assert x.dtype == np.float32 and x.tolist() == [[0, 1, 2], [3, 4, 5]]


def test_the_weights_are_downloaded():
    from jargon import downloads

    assert translator.WEIGHTS in downloads.TRANSLATOR.files
