"""What the macOS, Windows and Linux menus share: the pictures and every word they show."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from PIL import Image, ImageDraw

from jargon import downloads
from jargon.config import IS_LINUX, IS_MACOS
from jargon.daemon import State
from jargon.downloads import Download
from jargon.hotkey import example
from jargon.output import Delivered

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
    Delivered.COPIED: f"Copied — press {PASTE} to paste",
    Delivered.TYPED: "Typed",
    Delivered.NOTE: "Saved to a new note",
}
CHANGE_SHORTCUT = "Change shortcut…"
QUIT = "Quit Jargon"
ASK_TITLE = "Change shortcut"
ASK_TEXT = (
    f"Type modifiers and a key joined by +, e.g. {example()}. Put double, triple"
    + ("" if IS_LINUX else " or hold")
    + " in front for a gesture."
)
SAVE, CANCEL = "Save", "Cancel"
REJECTED = "That shortcut didn't work"
RUNNING = "Jargon is running"
RECENT = "Recent"
INSIGHTS = "Insights"
SHOW_INSIGHTS = "Show insights…"
RESET_INSIGHTS = "Reset insights…"
RESET_INSIGHTS_TEXT = (
    "Delete the counts of your words, dictations and speaking time? This can't be undone."
)
EDIT_VOCABULARY = "Edit vocabulary…"
EDIT_STYLES = "Edit styles…"
CUSTOM_INSTRUCTIONS = "Custom instructions…"  # the default style, in the same file
OPEN_NOTES = "Open notes folder"
PERMISSIONS = "Permissions…"  # macOS only
DOWNLOAD, REMOVE = "Download", "Remove"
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
VOICE_TEXT = (
    "Jargon can hear only your voice, and leave out anyone else speaking nearby. It tells "
    "voices apart on this computer with WeSpeaker CAM++ (Apache 2.0 licence; trained on "
    "VoxCeleb, CC BY 4.0), a 29 MB download. Nothing is sent anywhere.\n\nAfter it's "
    "downloaded, choose Learn my voice… and read a short passage aloud."
)
READER_TEXT = (
    "Jargon can read the selected text aloud, or the clipboard if nothing is selected. It speaks "
    "on this computer with Pocket TTS by Kyutai (CC BY 4.0), a 145 MB download. Nothing is sent "
    "anywhere.\n\nIts two voices are copied from speakers in the VCTK recordings (CC BY 4.0)."
    + (
        " Reading the selection needs the typing permission; without it, copy first."
        if IS_MACOS
        else ""
    )
)


@dataclass(frozen=True)
class ModelWords:
    """What the menu says about an optional download."""

    about: str  # before downloading it
    downloaded: str  # once it is
    removing: str = ""  # after what removing it frees


FOR_STYLES = "Styles that need it use it from your next dictation."
ONE_REWRITER = "With one rewriter, styles use that one."
MODELS = {
    downloads.SMALL: ModelWords(
        REWRITER_TEXT.format(size="0.8B", download="0.55 GB"), FOR_STYLES, ONE_REWRITER
    ),
    downloads.LARGE: ModelWords(
        REWRITER_TEXT.format(size="2B", download="1.5 GB"), FOR_STYLES, ONE_REWRITER
    ),
    downloads.TRANSLATOR: ModelWords(TRANSLATOR_TEXT, FOR_STYLES),
    downloads.VOICE: ModelWords(
        VOICE_TEXT,
        "Now choose Learn my voice… in the Voice filter menu, and read a passage aloud.",
        "Jargon hears every voice until it's downloaded again; it keeps your voiceprint.",
    ),
    downloads.READER: ModelWords(
        READER_TEXT,
        "Select some text, then press the read-aloud shortcut or use the Read aloud menu.",
    ),
}


def remove_text(model: Download) -> str:
    frees = f"This frees {model.size}. You can download it again from this menu."
    return f"{frees} {MODELS[model].removing}".strip()


def fetched(model: Download, ok: bool) -> tuple[str, str]:
    """The box shown when a download ends: its title and text."""
    if ok:
        return f"The {model.name} is downloaded", MODELS[model].downloaded
    return (
        f"Could not download the {model.name}",
        "Check the internet connection and try again from the menu.",
    )


READ_ALOUD = "Read aloud"
VOICE_NAMES = {"p286": "Newcastle man", "p269": "Newcastle woman"}  # speaker.VOICES
SPEEDS = (0.75, 1.0, 1.25, 1.5, 2.0)  # offered in the menu; config.toml takes 0.5 to 2


def speed_label(speed: float) -> str:
    return "Normal speed" if speed == 1 else f"{speed:g}× speed"


NOTHING_TO_READ = "Nothing to read: select some text first"


def read_label(reading: bool, shortcut: str) -> str:
    verb = "Stop reading" if reading else "Read selection"
    return f"{verb} ({shortcut})" if shortcut else verb


VOICE_FILTER = "Voice filter"
LEARN_VOICE, LEARN_AGAIN, FORGET_VOICE = (
    "Learn my voice…",
    "Learn my voice again…",
    "Forget my voice",
)
LEARN_TITLE, LEARN_DONE = "Read this aloud", "Done"
# About 30 seconds read aloud, with most of English's sounds. Written for Jargon.
PASSAGE = (
    "Jargon is learning how my voice sounds, so it can leave out anyone else who is talking "
    "nearby. I am reading this at my usual pace, the way I speak when I dictate. Quick brown "
    "foxes, shy owls and huge yellow bees share the garden behind the old church. On Thursday "
    "morning, Joe measured six pieces of plywood, then rang his sister about the judge's "
    "verdict. Would you rather visit a cool beach in June, or a cosy cabin in the frozen north?"
)
LEARN_TEXT = (
    "Jargon is listening now. Read this aloud at your usual pace, then click Done.\n\n" + PASSAGE
)
LEARNED = (
    "Jargon knows your voice",
    "From now on it hears only you. It keeps learning as you "
    "dictate. To turn it off, use the Voice filter menu.",
)
TOO_LITTLE = (
    "Jargon didn't hear enough",
    "Read the whole passage aloud, close to the microphone, then click Done. Nothing was changed.",
)


def learned(seconds: float) -> str:
    """The Voice filter submenu's line on what it has learned since the reading."""
    if seconds == 0:
        return "Learns from your dictations"
    if seconds < 60:
        return "Learned from under a minute of dictation"
    return f"Learned from {seconds // 60:.0f} min of dictation"


FORGET_TITLE = "Forget your voice?"
FORGET_TEXT = "Jargon deletes your voiceprint and hears every voice again."


def model_item(model: Download, status: str | int) -> tuple[str, bool]:
    """A download item's label and whether it can be chosen. status: "absent", "installed" or
    a download's progress in percent."""
    if status == "installed":
        return f"Remove {model.name} ({model.size})…", True
    if isinstance(status, int):
        return f"Downloading {model.name}… {status}%", False
    return f"Download {model.name} ({model.size})…", True


NEEDS = {
    "rewriter": "Styles with an instruction need the rewriter: download it from this menu",
    "translator": "Styles that translate need the translator: download it from this menu",
    "reader": "Reading aloud needs its model: download it from the Read aloud menu",
}
RECENT_LENGTH = 40  # characters of each dictation shown in the Recent menu


def recent_label(when: datetime, text: str) -> str:
    """'09:41  The first forty characters of what was said…'."""
    short = " ".join(text.split())
    if len(short) > RECENT_LENGTH:
        short = short[:RECENT_LENGTH].rstrip() + "…"
    return f"{when:%H:%M}  {short}"


def result(how: Delivered | str) -> str:
    """Where a dictation went, or a problem to show as it is."""
    return RESULTS[how] if isinstance(how, Delivered) else how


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
