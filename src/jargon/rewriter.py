"""The optional rewriter: Qwen3.5 (Apache 2.0), 4-bit ONNX, following a style's instruction.

Two sizes, either downloaded from the menu or with `jargon download --rewriter small|large`:
small (0.8B, 0.55 GB, a few seconds) and large (2B, 1.5 GB, better but slower). The large one
is used when both are there. Never bundled; runs on the same onnxruntime as the speech model.
"""

from __future__ import annotations

import logging
import re
import time

import numpy as np

from jargon.downloads import LARGE, SMALL, Download
from jargon.idle import Idle

log = logging.getLogger(__name__)

# Measured on both sizes with eight instructions (email, bullets, formal, casual, summary,
# grammar only, tweet, question) on a short and a long dictation. An earlier prompt said "if the
# instruction does not fit the text, return the text with its grammar fixed": the large one then
# often just fixed the grammar (a short dictation was never made an email or a tweet).
SYSTEM = (
    "You rewrite text that the user dictated. Always do what their instruction asks, even when "
    "it changes the form: an email, a list, a tweet, a question, a summary. Keep the meaning and "
    "the facts. Add only what that form needs, such as a greeting or sign-off, and never new "
    "facts, names or placeholders in brackets. Reply with only the rewritten text: no comments, "
    "no questions, no refusals."
)
# The large one follows worked examples best: with these it wrote every form asked for. The
# small one did worse with them (no email, a wrong question), so it gets the rules alone.
EXAMPLES = (
    (
        "Rewrite as a short email.",
        "so the printer on the second floor is broken again can someone call the repair people",
        "Hi all,\n\nThe printer on the second floor is broken again. Could someone call the "
        "repair people?\n\nThanks",
    ),
    (
        "Write it as a tweet.",
        "um we just shipped the new search page and honestly it's way faster",
        "We just shipped the new search page, and it's way faster! 🚀",
    ),
)
PLACEHOLDER = re.compile(r" ?\[[^\[\]\n]{1,40}\]")  # "[Your Name]", which no one dictates
# A reply that starts like this is the model declining, not a rewrite.
REFUSAL = re.compile(
    r"(i cannot|i can't|i can not|i am unable to|i'm unable to|i won't|as an ai)\b"
    r".{0,40}\b(fulfil|help|assist|rewrite|generate|do that|comply|provide)",
    re.I,
)
TIMEOUT_SECONDS = 30.0  # then the text is delivered as the rules left it


def installed(faster: bool = False) -> Download | None:
    """The size to use: the large one if it is there, unless the faster one is wanted and
    there too; None if neither is."""
    order = (SMALL, LARGE) if faster else (LARGE, SMALL)
    return next((size for size in order if size.installed()), None)


def _turn(role: str, content: str) -> str:
    return f"<|im_start|>{role}\n{content}<|im_end|>\n"


def _ask(instruction: str, text: str) -> str:
    return f"Instruction: {instruction}\n\nText:\n{text}"


def opening(examples: bool) -> str:
    """The start of every prompt, in Qwen's chat format: the rules, then EXAMPLES if wanted.
    The same each time, so the model reads it once, when it loads."""
    shown = EXAMPLES if examples else ()
    return _turn("system", SYSTEM) + "".join(
        _turn("user", _ask(i, t)) + _turn("assistant", a) for i, t, a in shown
    )


def request(instruction: str, text: str) -> str:
    """The rest of the prompt: this dictation, then the reply's start with thinking off."""
    return _turn("user", _ask(instruction, text)) + "<|im_start|>assistant\n<think>\n\n</think>\n\n"


def clean(text: str) -> str:
    """Drop a preamble the model sometimes adds ("Here is the rewritten text:") and quotes.

    Raises ValueError if the model declined, so that the text is delivered as it was.
    """
    text = text.strip()
    if REFUSAL.match(text):
        raise ValueError(f"The rewriter declined: {text[:80]}")
    first, _, rest = text.partition("\n")
    preamble = r"(here is|here's|i have rewritten|i've rewritten|sure|certainly)\b"
    if rest.strip() and (re.match(preamble, first, re.I) or first.rstrip().endswith(":")):
        text = rest.strip()
    if len(text) > 1 and text[0] == text[-1] and text[0] in "\"'“”":
        text = text[1:-1].strip()
    text = PLACEHOLDER.sub("", text).replace(" ,", ",")  # "Hi [Name]," -> "Hi,"
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class Rewriter:
    """Loads on first use and unloads after `idle_seconds` without a rewrite."""

    def __init__(self, threads: int = 4, idle_seconds: float = 600) -> None:
        self._model: Idle[Download, _Model] = Idle(
            "rewriter", lambda size: _Model(size, threads), idle_seconds
        )

    def rewrite(self, instruction: str, text: str, size: Download | None = None) -> str:
        """size: which rewriter; by default, installed()'s choice."""
        size = size or installed()
        if size is None:
            raise FileNotFoundError("The rewriter is not downloaded")
        return self._model.use(
            size, lambda model: clean(model.generate(instruction, text, TIMEOUT_SECONDS))
        )

    def unload(self) -> None:
        self._model.unload()


class _Model:
    def __init__(self, size: Download, threads: int) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        where = size.folder()
        self.tokenizer = Tokenizer.from_file(str(where / "tokenizer.json"))
        self.stop = {self.tokenizer.token_to_id(t) for t in ("<|im_end|>", "<|endoftext|>")}
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        cpu = ["CPUExecutionProvider"]  # as in transcriber.py: never OpenVINO or others
        split = (where / "onnx/embed_tokens_q4.onnx").exists()  # the large one, in two parts
        decoder = "onnx/decoder_model_merged_q4.onnx" if split else "onnx/model_q4.onnx"
        self.session = ort.InferenceSession(str(where / decoder), options, providers=cpu)
        self.embed = (
            ort.InferenceSession(str(where / "onnx/embed_tokens_q4.onnx"), options, providers=cpu)
            if split
            else None
        )
        self.inputs = {i.name: i for i in self.session.get_inputs()}
        self.outputs = [o.name for o in self.session.get_outputs()]
        # Each output after the logits is the state the next step reads back.
        self.feeds_back = [
            o.replace("present_", "past_").replace("present.", "past_key_values.")
            for o in self.outputs[1:]
        ]
        # The model's state after reading the opening; each rewrite starts from it.
        opened = self._encode(opening(examples=size.key == LARGE.key))
        _, self.opened, self.opened_length = self._step(opened, self._empty_state(), 0)

    def _encode(self, text: str) -> list[int]:
        return self.tokenizer.encode(text, add_special_tokens=False).ids

    def _step(
        self, feed: list[int], state: dict[str, np.ndarray], seen: int
    ) -> tuple[int, dict[str, np.ndarray], int]:
        """Read `feed` after `seen` tokens: the most likely next token, the new state, and
        how many tokens have now been read."""
        seen += len(feed)
        ids = np.array([feed], np.int64)
        inputs = {"attention_mask": np.ones((1, seen), np.int64), **state}
        if self.embed is not None:
            inputs["inputs_embeds"] = self.embed.run(None, {"input_ids": ids})[0]
            positions = np.arange(seen - len(feed), seen, dtype=np.int64)[None]
            inputs["position_ids"] = np.stack([positions] * 3)
        else:
            inputs["input_ids"] = ids
        if "num_logits_to_keep" in self.inputs:
            inputs["num_logits_to_keep"] = np.array(1, np.int64)
        results = self.session.run(None, inputs)
        state = dict(zip(self.feeds_back, results[1:], strict=True))
        return int(results[0][0, -1].argmax()), state, seen

    def _empty_state(self) -> dict[str, np.ndarray]:
        state = {}
        for name, i in self.inputs.items():
            if name.startswith("past_"):
                shape = [
                    1 if d == "batch_size" else 0 if isinstance(d, str) else d for d in i.shape
                ]
                state[name] = np.zeros(shape, np.float32)
        return state

    def generate(self, instruction: str, text: str, timeout: float) -> str:
        """Greedy decoding, thinking off, at most about twice the length of the text."""
        feed = self._encode(request(instruction, text))
        # Room for what a form adds, such as an email's greeting and sign-off.
        limit = 2 * len(self._encode(text)) + 60
        deadline = time.monotonic() + timeout
        state, seen, out = self.opened, self.opened_length, []
        for _ in range(limit):
            if time.monotonic() > deadline:
                raise TimeoutError(f"The rewriter took more than {timeout:.0f} s")
            token, state, seen = self._step(feed, state, seen)
            if token in self.stop:
                break
            out.append(token)
            feed = [token]
        return self.tokenizer.decode(out)
