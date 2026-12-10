"""What the Windows and Linux tray icons share: the microphone drawing and the wording."""

from __future__ import annotations

from PIL import Image, ImageDraw

from jargon.daemon import State

COLOURS = {State.IDLE: "#e8e8e8", State.RECORDING: "#e5383b", State.TRANSCRIBING: "#f4a261"}
STATUS = {State.IDLE: "Ready", State.RECORDING: "Recording…", State.TRANSCRIBING: "Transcribing…"}
RESULTS = {"copied": "Copied — press Ctrl+V to paste", "typed": "Typed"}


def microphone(colour: str, size: int = 64) -> Image.Image:
    """A simple microphone glyph on a transparent background."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    u = size / 16
    draw.rounded_rectangle((5 * u, 1 * u, 11 * u, 10 * u), radius=3 * u, fill=colour)
    draw.arc((3 * u, 4 * u, 13 * u, 13 * u), start=0, end=180, fill=colour, width=round(u))
    draw.line((8 * u, 13 * u, 8 * u, 15 * u), fill=colour, width=round(u))
    draw.line((5 * u, 15 * u, 11 * u, 15 * u), fill=colour, width=round(u))
    return image
