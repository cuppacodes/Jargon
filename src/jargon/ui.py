"""What the macOS, Windows and Linux menus share: the pictures and every word they show."""

from __future__ import annotations

from datetime import datetime

from PIL import Image, ImageDraw

from jargon.config import IS_MACOS
from jargon.daemon import State
from jargon.hotkey import example

# The menu-bar/tray microphone. macOS draws the idle one in black and tints it to suit the
# menu bar; Windows and Linux use light grey, for their dark panels.
COLOURS = {
    State.IDLE: "#e8e8e8",
    State.RECORDING: "#e5383b",
    State.TRANSCRIBING: "#f4a261",
    State.REWRITING: "#9b5de5",
}
APP_BACKGROUND = "#1f2937"  # the app icon: a white microphone on this (as packaging/app/jargon.svg)

PASTE = "Cmd+V" if IS_MACOS else "Ctrl+V"
RESULTS = {
    "copied": f"Copied — press {PASTE} to paste",
    "typed": "Typed",
    "note": "Saved to a new note",
}
CHANGE_SHORTCUT = "Change shortcut…"
QUIT = "Quit Jargon"
ASK_TITLE = "Change shortcut"
ASK_TEXT = f"Type modifiers and a key joined by +, e.g. {example()}."
SAVE, CANCEL = "Save", "Cancel"
REJECTED = "That shortcut didn't work"
RUNNING = "Jargon is running"
RECENT = "Recent"
EDIT_VOCABULARY = "Edit vocabulary…"
EDIT_STYLES = "Edit styles…"
CUSTOM_INSTRUCTIONS = "Custom instructions…"  # the default style, in the same file
OPEN_NOTES = "Open notes folder"
DOWNLOAD_SMALL = "Download rewriter: faster (0.55 GB)…"
DOWNLOAD_LARGE = "Download rewriter: better (1.5 GB)…"
DOWNLOAD_TRANSLATOR = "Download translator (90 MB)…"
DOWNLOAD, REMOVE = "Download", "Remove"
DOWNLOAD_ITEMS = [DOWNLOAD_SMALL, DOWNLOAD_LARGE, DOWNLOAD_TRANSLATOR]  # labels change
# Items that open the user's own files or fetch an optional model, in menu order; each menu
# calls on_open(item).
FILE_ITEMS = [
    CUSTOM_INSTRUCTIONS,
    EDIT_STYLES,
    EDIT_VOCABULARY,
    OPEN_NOTES,
    DOWNLOAD_SMALL,
    DOWNLOAD_LARGE,
    DOWNLOAD_TRANSLATOR,
]
REWRITER_TEXT = (
    "Styles with an instruction (in styles.toml) are rewritten on this computer by Qwen3.5 "
    "{size} (Apache 2.0 licence), a {download} download. Nothing is sent anywhere."
)
TRANSLATOR_TEXT = (
    'Styles with translate = "fr" (or de, el, es, it, nl, pl, pt, ro) are translated on this '
    "computer by versorMT-EU10 by Software Mansion S.A. (ai.swmansion.com), a 90 MB download.\n\n"
    "Its licence is free for people and organisations with under US$1M yearly revenue. Larger "
    "companies need Software Mansion's own licence to use it for work."
)
REMOVE_TEXT = (
    "This frees {size}. You can download it again from this menu. If both rewriters are "
    "downloaded, styles use the better one."
)
DOWNLOADED_TEXT = "Styles that need it use it from your next dictation."


def model_item(name: str, size: str, status: str | int) -> tuple[str, bool]:
    """A download item's label and whether it can be chosen. status: "absent", "installed" or
    a download's progress in percent."""
    if status == "installed":
        return f"Remove {name} ({size})…", True
    if isinstance(status, int):
        return f"Downloading {name}… {status}%", False
    return f"Download {name} ({size})…", True


NEEDS = {
    "rewriter": "Styles with an instruction need the rewriter: download it from this menu",
    "translator": "Styles that translate need the translator: download it from this menu",
}
RECENT_LENGTH = 40  # characters of each dictation shown in the Recent menu


def recent_label(when: datetime, text: str) -> str:
    """'09:41  The first forty characters of what was said…'."""
    short = " ".join(text.split())
    if len(short) > RECENT_LENGTH:
        short = short[:RECENT_LENGTH].rstrip() + "…"
    return f"{when:%H:%M}  {short}"


def result(how: str) -> str:
    """How a dictation was delivered ("copied", ...), or a problem to show as it is."""
    return RESULTS.get(how, how)


def status(state: State, result: str, shortcut: str, style: str = "") -> str:
    """The menu's first line. shortcut: e.g. 'Ctrl+Alt+J', or empty if there is none.

    style: the recording's style, shown unless it is the default one.
    """
    if state is State.TRANSCRIBING:
        return "Transcribing…"
    if state is State.REWRITING:
        return "Rewriting…"
    if state is State.RECORDING:
        recording = f"Recording ({style})…" if style and style != "default" else "Recording…"
        return f"{recording} press {shortcut} to stop" if shortcut else recording
    return result or (f"Ready — press {shortcut} to dictate" if shortcut else "Ready")


def toggle_label(state: State, shortcut: str) -> str:
    verb = "Stop" if state is State.RECORDING else "Start"
    return f"{verb} dictation ({shortcut})" if shortcut else f"{verb} dictation"


def how_to_dictate(shortcut: str) -> str:
    return f"Press {shortcut} to dictate." if shortcut else ""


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
