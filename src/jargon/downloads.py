"""Every model Jargon can download, described once: where it comes from, the files it needs
and where they go. Only `jargon download` and the menu's download items fetch anything.

Most come from Hugging Face. The read-aloud model, exported for Jargon, is attached to one of
Jargon's own GitHub releases; each file's SHA-256 is checked, so a changed file is refused.

(nix/models.nix pins the speech model too, for NixOS; keep its revision the same.)
"""

from __future__ import annotations

import hashlib
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from jargon import config as cfg


@dataclass(frozen=True)
class Download:
    key: str  # as in `jargon download` and the menu: "speech", "small", "large", "translator"
    name: str  # what the menu calls it, e.g. "rewriter: faster"
    repo: str  # on Hugging Face, or GitHub for a release
    revision: str  # or the release's tag
    files: tuple[str, ...]  # all there means it is installed
    folder_name: str  # in the models folder
    size: str = ""  # e.g. "0.55 GB"
    bytes: int = 0  # about how much it downloads, for the progress
    needed_by: str = ""  # what needs it: "rewriter", "translator", "voice" or "reader"
    sha256: tuple[str, ...] = ()  # one per file: from a GitHub release, checked

    def folder(self) -> Path:
        return cfg.models_dir() / self.folder_name

    def installed(self) -> bool:
        return all((self.folder() / f).exists() for f in self.files)

    def fetch(self) -> None:
        from huggingface_hub import snapshot_download

        self.folder().mkdir(parents=True, exist_ok=True)
        if self.sha256:
            release = f"https://github.com/{self.repo}/releases/download/{self.revision}"
            for name, digest in zip(self.files, self.sha256, strict=True):
                fetch_checked(f"{release}/{name}", self.folder() / name, digest)
            return
        snapshot_download(
            self.repo,
            revision=self.revision,
            allow_patterns=list(self.files),
            local_dir=str(self.folder()),
        )

    def progress(self) -> int:
        """How much of it is on disk so far, 0 to 99 (unfinished files included)."""
        files = self.folder().rglob("*") if self.folder().exists() else []
        done = sum(f.stat().st_size for f in files if f.is_file())
        return min(99, done * 100 // self.bytes)

    def remove(self) -> None:
        shutil.rmtree(self.folder(), ignore_errors=True)


def fetch_checked(url: str, path: Path, sha256: str) -> None:
    """Download `url` to `path` if its SHA-256 is `sha256`; else leave nothing and raise."""
    if path.exists() and _sha256(path) == sha256:
        return
    part = path.with_name(path.name + ".part")
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as response, part.open("wb") as f:
        while chunk := response.read(1 << 20):
            digest.update(chunk)
            f.write(chunk)
    if digest.hexdigest() != sha256:
        part.unlink()
        raise OSError(f"{path.name} is not the file Jargon expects")
    part.replace(path)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


SPEECH = Download(
    "speech",
    "speech model",
    "istupakov/parakeet-tdt-0.6b-v2-onnx",
    "0bbb45a3365852604aef28b538a8f066f4ccaa85",
    ("config.json", "vocab.txt", "encoder-model.int8.onnx", "decoder_joint-model.int8.onnx"),
    cfg.MODEL,
)
SMALL = Download(
    "small",
    "rewriter: faster",
    "onnx-community/Qwen3.5-0.8B-Text-ONNX",
    "25cdf33f386b487a25f3d743e86442517bdb77ff",
    ("tokenizer.json", "onnx/model_q4.onnx", "onnx/model_q4.onnx_data"),
    "rewriter-small",
    "0.55 GB",
    571_000_000,
    "rewriter",
)
LARGE = Download(
    "large",
    "rewriter: better",
    "onnx-community/Qwen3.5-2B-ONNX",
    "315216e893038beefcc6eba41ac168913dd0d879",
    (
        "tokenizer.json",
        "onnx/decoder_model_merged_q4.onnx",
        "onnx/decoder_model_merged_q4.onnx_data",
        "onnx/embed_tokens_q4.onnx",
        "onnx/embed_tokens_q4.onnx_data",
    ),
    "rewriter-large",
    "1.5 GB",
    1_564_000_000,
    "rewriter",
)
TRANSLATOR = Download(
    "translator",
    "translator",
    "software-mansion/versorMT-EU10",
    "11ebda936392a389bda04e6fd4a04c6799355fbd",
    ("config.json", "LICENSE", "model/tokenizer.json", "model/safetensors/fp16/model.safetensors"),
    "versorMT-EU10",
    "90 MB",
    93_500_000,
    "translator",
)
VOICE = Download(
    "voice",
    "voice filter",
    "Wespeaker/wespeaker-voxceleb-campplus",
    "acf623ad8ca746e50baa432255cf8fc57c669c45",
    ("voxceleb_CAM++.onnx",),
    "voice-campplus",
    "29 MB",
    29_292_449,
    "voice",
)
READER = Download(  # Kyutai's Pocket TTS, exported by packaging/export-speaker.py
    "reader",
    "read-aloud model",
    "cuppacodes/Jargon",
    "read-aloud-2026-10-r2",  # r1 had an 8-bit decoder, which hissed
    ("tokenizer.json", "text.npy", "state.json", "step-int8.onnx", "decoder.onnx"),
    "read-aloud-2026-10-r2",
    "145 MB",
    143_943_062,
    "reader",
    (
        "c458d19406399648ac02229c158a32e9e85015da0141993940c8cc41e70233dc",
        "7e65dbe412e8a1687f01a5a022e8f4ef269be561f5350ae45613b94d5ad50396",
        "dff9459c7418b5ef87d7163d8f0fc719ef689b7fbaf694a079dfd17e0996ccab",
        "67c9230fa0912e8bc998aacd359d7e0d40086ac19f5506ec045fd2fdbf10131d",
        "b40b9b20ab8bd2c00d25cf7539308c63553a1e28387415462a82e0596fd1203a",
    ),
)
ALL = {d.key: d for d in (SPEECH, SMALL, LARGE, TRANSLATOR, VOICE, READER)}
OPTIONAL = (SMALL, LARGE, TRANSLATOR)  # never bundled; downloaded from the menu, in this order
