"""The optional translator: versorMT-EU10 by Software Mansion S.A. (ai.swmansion.com), in NumPy.

A 45M-parameter encoder-decoder that translates between ten European languages. Jargon reads
the model's own weights, unchanged, and runs the same network and beam search as its reference
code (github.com/software-mansion-labs/versorMT-EU10, Apache 2.0). The weights are under the
Software Mansion AI License: free for people and organisations under US$1M yearly revenue;
larger companies need Software Mansion's licence for work use. They are never bundled: the user
downloads them from the menu or with `jargon download --translator`.

Parakeet transcribes English, so the source is always English.
"""

from __future__ import annotations

import json
import logging
import re
import struct
import threading
from pathlib import Path

import numpy as np

from jargon import config as cfg

log = logging.getLogger(__name__)

REPO = "software-mansion/versorMT-EU10"
REVISION = "11ebda936392a389bda04e6fd4a04c6799355fbd"
WEIGHTS = "model/safetensors/fp16/model.safetensors"
FILES = ["config.json", "LICENSE", "model/tokenizer.json", WEIGHTS]
SIZE = "90 MB"
SOURCE = "en"
LANGUAGES = {
    "de": "German",
    "el": "Greek",
    "es": "Spanish",
    "fr": "French",
    "it": "Italian",
    "nl": "Dutch",
    "pl": "Polish",
    "pt": "Portuguese",
    "ro": "Romanian",
}
CREDIT = "versorMT-EU10 by Software Mansion S.A. (ai.swmansion.com)"
UNK, BOS, EOS = 0, 1, 2
CHUNK_TOKENS = 400  # the model reads at most 512 tokens at once


def folder() -> Path:
    return cfg.models_dir() / "versorMT-EU10"


def installed() -> bool:
    return (folder() / WEIGHTS).exists()


def download() -> None:
    from huggingface_hub import snapshot_download

    snapshot_download(REPO, revision=REVISION, allow_patterns=FILES, local_dir=str(folder()))


class Translator:
    """Loads on first use and unloads after `idle_seconds` without a translation."""

    def __init__(self, idle_seconds: float = 600) -> None:
        self._idle_seconds = idle_seconds
        self._network: _Network | None = None
        self._tokenizer = None
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None

    def translate(self, text: str, target: str) -> str:
        """English `text` into language `target`, line by line (the model drops line breaks)."""
        with self._lock:
            if self._timer:
                self._timer.cancel()
            if self._network is None:
                from tokenizers import Tokenizer

                log.info("Loading the translator")
                self._network = _Network(folder())
                self._tokenizer = Tokenizer.from_file(str(folder() / "model/tokenizer.json"))
            lines = [self._line(line, target) for line in text.split("\n")]
            self._timer = threading.Timer(self._idle_seconds, self.unload)
            self._timer.daemon = True
            self._timer.start()
            return "\n".join(lines)

    def unload(self) -> None:
        with self._lock:
            self._network = self._tokenizer = None

    def _line(self, line: str, target: str) -> str:
        bullet = re.match(r"\s*[-•*]\s+", line)
        prefix, line = (bullet.group(), line[bullet.end() :]) if bullet else ("", line)
        if not line.strip():
            return prefix + line
        out = []
        for piece in self._pieces(line):
            tokens = self._network.translate(piece, SOURCE, target)
            out.append(self._tokenizer.decode(tokens))
        return prefix + " ".join(out)

    def _pieces(self, line: str) -> list[list[int]]:
        """Token ids of the line, in runs of whole sentences that the model can read at once."""
        pieces: list[list[int]] = [[]]
        for sentence in re.split(r"(?<=[.!?])\s+", line.strip()):
            ids = self._tokenizer.encode(sentence, add_special_tokens=False).ids[:CHUNK_TOKENS]
            if pieces[-1] and len(pieces[-1]) + len(ids) > CHUNK_TOKENS:
                pieces.append([])
            pieces[-1] = pieces[-1] + ids
        return [p for p in pieces if p]


def _read_safetensors(path: Path) -> dict[str, np.ndarray]:
    raw = path.read_bytes()
    size = struct.unpack("<Q", raw[:8])[0]
    header = json.loads(raw[8 : 8 + size])
    types = {"F32": np.float32, "F16": np.float16, "I64": np.int64}
    tensors = {}
    for name, info in header.items():
        if name == "__metadata__":
            continue
        start, end = info["data_offsets"]
        kind = np.dtype(types[info["dtype"]])
        t = np.frombuffer(raw, kind, (end - start) // kind.itemsize, 8 + size + start)
        t = t.reshape(info["shape"])
        tensors[name] = t.astype(np.float32) if kind == np.float16 else t
    return tensors


def _layer_norm(x: np.ndarray, weight: np.ndarray, bias: np.ndarray) -> np.ndarray:
    mean = x.mean(-1, keepdims=True)
    var = ((x - mean) ** 2).mean(-1, keepdims=True)
    return (x - mean) / np.sqrt(var + 1e-5) * weight + bias


class _Network:
    """The network of versormt/network.py and layers.py, for one sentence at a time."""

    def __init__(self, where: Path) -> None:
        self.cfg = c = json.loads((where / "config.json").read_text(encoding="utf-8"))
        self.w = w = _read_safetensors(where / WEIGHTS)
        self.languages = c["languages"]
        self.heads, self.dh = c["heads"], c["d_model"] // c["heads"]
        table = w["embeddings"].copy()
        table[w["head_empty"]] = w["head_extra"]
        self.out_table_t = np.ascontiguousarray(table.T)
        half = np.arange(0, self.dh, 2, dtype=np.float32) / self.dh
        angles = np.arange(c["max_length"] + 2, dtype=np.float32)[:, None] / 10000**half
        self.cos, self.sin = np.cos(angles), np.sin(angles)

    def _linear(self, x: np.ndarray, name: str, bias: bool = True) -> np.ndarray:
        y = x @ self.w[name + ".weight"].T
        return y + self.w[name + ".bias"] if bias else y

    def _split(self, t: np.ndarray) -> np.ndarray:  # [rows, length, d] -> [rows, heads, length, dh]
        return t.reshape(t.shape[0], t.shape[1], self.heads, self.dh).transpose(0, 2, 1, 3)

    def _rope(self, t: np.ndarray, start: int) -> np.ndarray:
        cos, sin = self.cos[start : start + t.shape[2]], self.sin[start : start + t.shape[2]]
        a, b = np.split(t, 2, axis=-1)
        return np.concatenate([a * cos - b * sin, a * sin + b * cos], -1)

    def _attend(self, q: np.ndarray, k: np.ndarray, v: np.ndarray, name: str) -> np.ndarray:
        scores = q @ k.transpose(0, 1, 3, 2) / np.sqrt(self.dh)
        scores = np.exp(scores - scores.max(-1, keepdims=True))
        out = (scores / scores.sum(-1, keepdims=True)) @ v
        return self._linear(
            out.transpose(0, 2, 1, 3).reshape(q.shape[0], q.shape[2], -1), name + ".out_proj"
        )

    def _swiglu(self, x: np.ndarray, name: str) -> np.ndarray:
        a, b = np.split(self._linear(x, name + ".w13", bias=False), 2, -1)
        return self._linear(a / (1 + np.exp(-a)) * b, name + ".w2", bias=False)

    def _norm(self, x: np.ndarray, name: str) -> np.ndarray:
        return _layer_norm(x, self.w[name + ".weight"], self.w[name + ".bias"])

    def _encode(self, ids: np.ndarray, x: int, y: int) -> np.ndarray:
        rotate = self.w["maps"][x] @ self.w["maps"][y].T
        h = self._linear((self.w["embeddings"][ids] @ rotate)[None], "src_proj")
        for _ in range(self.cfg["encoder_loops"]):
            for i in range(self.cfg["encoder_layers"]):
                p = f"encoder.{i}"
                qkv = np.split(self._linear(h, p + ".self_attn.in_proj"), 3, -1)
                q, k, v = (self._split(t) for t in qkv)
                attended = self._attend(self._rope(q, 0), self._rope(k, 0), v, p + ".self_attn")
                h = self._norm(h + attended, p + ".norm_sa")
                h = self._norm(h + self._swiglu(h, p + ".ff"), p + ".norm_ff")
        return h

    def _step(self, tokens: np.ndarray, cache: list[dict], position: int) -> np.ndarray:
        w, d = self.w, self.cfg["d_model"]
        x = self._linear(w["embeddings"][tokens][:, None], "src_proj")
        x = x + (tokens == BOS)[:, None, None] * w["bos"]
        for i, c in enumerate(cache):
            p = f"decoder.{i}"
            qkv = np.split(self._linear(x, p + ".self_attn.in_proj"), 3, -1)
            q, k, v = (self._split(t) for t in qkv)
            c["k"] = np.concatenate([c["k"], self._rope(k, position)], 2)
            c["v"] = np.concatenate([c["v"], v], 2)
            q = self._rope(q, position)
            x = self._norm(x + self._attend(q, c["k"], c["v"], p + ".self_attn"), p + ".norm_sa")
            weight, bias = (
                w[p + ".cross_attn.in_proj.weight"][:d],
                w[p + ".cross_attn.in_proj.bias"],
            )
            q = self._split(x @ weight.T + bias[:d])
            norm = np.maximum(np.linalg.norm(q, axis=-1, keepdims=True), 1e-6)
            q = q * np.minimum(self.cfg["cross_attention_query_cap"] / norm, 1)
            x = self._norm(x + self._attend(q, c["mk"], c["mv"], p + ".cross_attn"), p + ".norm_ca")
            ff = self._swiglu(x, p + ".ff.shared")
            expert = (x @ w[p + ".ff.router.weight"].T).argmax(-1)[:, 0]
            for e in range(self.cfg["decoder_moe"]["experts"]):
                rows = expert == e
                if rows.any():
                    ff[rows] += self._swiglu(x[rows], f"{p}.ff.experts.{e}")
            x = self._norm(x + ff, p + ".norm_ff")
        return self._linear(x[:, -1], "head_proj") @ self.out_table_t + w["head_bias"]

    def translate(self, ids: list[int], source: str, target: str) -> list[int]:
        """Beam search as in the reference: beam 4, no repeated 3-grams, a length penalty."""
        settings = self.cfg["decoding"]
        k, alpha, no_repeat = (
            settings[s] for s in ("beam", "length_penalty_alpha", "no_repeat_ngram")
        )
        x, y = self.languages.index(source), self.languages.index(target)
        memory = self._encode(np.array(ids[: self.cfg["max_length"]]), x, y)
        d, rotation = self.cfg["d_model"], self.w["hidden_rotations"][y]
        cache = []
        for i in range(self.cfg["decoder_layers"]):
            p = f"decoder.{i}.cross_attn.in_proj"
            kv = memory @ (self.w[p + ".weight"][d:] @ rotation.T).T + self.w[p + ".bias"][d:]
            mk, mv = (np.repeat(self._split(t), k, 0) for t in np.split(kv, 2, -1))
            empty = np.zeros((k, self.heads, 0, self.dh), np.float32)
            cache.append({"mk": mk, "mv": mv, "k": empty, "v": empty})
        rows = [[BOS] for _ in range(k)]
        scores = np.full(k, -np.inf, np.float32)
        scores[0] = 0  # the beams start the same: keep one
        done = [False] * k
        for position in range(self.cfg["max_length"] - 1):
            logits = self._step(np.array([row[-1] for row in rows]), cache, position)
            logits -= logits.max(-1, keepdims=True)
            logp = logits - np.log(np.exp(logits).sum(-1, keepdims=True))
            logp[:, UNK] = -np.inf
            for r, row in enumerate(rows):
                if done[r]:
                    logp[r] = -np.inf
                    logp[r, EOS] = 0
                elif len(row) >= no_repeat:  # ban a token that would repeat an n-gram
                    tail = row[len(row) - no_repeat + 1 :]
                    for i in range(len(row) - no_repeat + 1):
                        if row[i : i + no_repeat - 1] == tail:
                            logp[r, row[i + no_repeat - 1]] = -np.inf
            total = scores[:, None] + logp
            best = np.argpartition(-total, k, axis=1)[:, :k]  # the k best of each row
            values = np.take_along_axis(total, best, 1).reshape(-1)
            order = sorted(range(k * k), key=lambda j: (-values[j], j))[:k]
            pick = [j // k for j in order]
            tokens = [int(best.reshape(-1)[j]) for j in order]
            for c in cache:
                c["k"], c["v"] = c["k"][pick], c["v"][pick]
            rows = [rows[p] + [t] for p, t in zip(pick, tokens, strict=True)]
            done = [done[p] or t == EOS for p, t in zip(pick, tokens, strict=True)]
            scores = np.array([values[j] for j in order], np.float32)
            if all(done):
                break
        lengths = np.array([row.index(EOS) if EOS in row else len(row) for row in rows])
        row = rows[int(np.argmax(scores / ((5 + lengths) / 6) ** alpha))]
        return row[1 : row.index(EOS)] if EOS in row else row[1:]
