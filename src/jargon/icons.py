"""The pictures the macOS, Windows and Linux menus share: the microphone and the app's icon."""

from __future__ import annotations

from PIL import Image, ImageDraw

from jargon.daemon import State

# The menu-bar/tray microphone. macOS draws the idle one in black and tints it to suit the
# menu bar; Windows and Linux use light grey, for their dark panels.
COLOURS = {
    State.IDLE: "#e8e8e8",
    State.RECORDING: "#e5383b",
    State.TRANSCRIBING: "#f4a261",
    State.REWRITING: "#9b5de5",
}
APP_BACKGROUND = "#1f2937"  # the app icon: a white microphone on this (as packaging/app/jargon.svg)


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


def app_icon(size: int = 1024) -> Image.Image:
    """The app's own icon (Dock, Start menu, app list): the same on every system."""
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(image).rounded_rectangle(
        (0, 0, size - 1, size - 1), radius=size * 56 // 256, fill=APP_BACKGROUND
    )
    glyph = microphone("#f9fafb", size * 3 // 4)
    offset = (size - glyph.width) // 2
    image.alpha_composite(glyph, (offset, offset))
    return image
