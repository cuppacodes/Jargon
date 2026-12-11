"""Windows system-tray icon: state, last result, settings, shortcut and Quit (as on macOS)."""

from __future__ import annotations

import threading
from collections.abc import Callable

import pystray

from jargon import ui
from jargon.daemon import State
from jargon.hotkey import describe, friendly, parse
from jargon.settings import KEYS, LABELS, Settings


class Tray:
    def __init__(
        self,
        hotkey: str,
        on_toggle: Callable[[], None],
        on_change_hotkey: Callable[[str], None],
        settings: Settings,
        on_copy: Callable[[str], None] = lambda text: None,
        on_open: Callable[[str], None] = lambda item: None,
        label_for: Callable[[str], tuple[str, bool]] = lambda item: (item, True),
    ) -> None:
        """on_copy: copies a dictation chosen from the Recent menu to the clipboard.

        on_open: opens the file behind one of ui.FILE_ITEMS.
        label_for: a download item's current label, and whether it can be chosen.
        """
        self._on_open = on_open
        self._label_for = lambda item: (
            label_for(item) if item in ui.DOWNLOAD_ITEMS else (item, True)
        )
        self._on_copy = on_copy
        self._recent: list = []
        self._on_toggle = on_toggle
        self._on_change_hotkey = on_change_hotkey
        self._settings = settings
        self._hotkey = hotkey
        self._state = State.IDLE
        self._style = ""
        self._result = ""
        self._asking = threading.Lock()  # one Change shortcut box at a time
        self._images = {state: ui.microphone(colour) for state, colour in ui.COLOURS.items()}

        item = pystray.MenuItem
        self._icon = pystray.Icon(
            "jargon",
            self._images[State.IDLE],
            "Jargon",
            menu=pystray.Menu(
                item(lambda _: self._status(), None, enabled=False),
                item(
                    lambda _: ui.toggle_label(self._state, describe(self._hotkey)),
                    lambda: self._on_toggle(),
                    enabled=lambda _: self._state in (State.IDLE, State.RECORDING),
                    default=True,
                ),
                pystray.Menu.SEPARATOR,
                item(
                    ui.RECENT,
                    pystray.Menu(lambda: map(self._recent_item, self._recent)),
                    enabled=lambda _: bool(self._recent),
                ),
                pystray.Menu.SEPARATOR,
                *(self._setting_item(key) for key in KEYS),
                pystray.Menu.SEPARATOR,
                *(self._file_item(label) for label in ui.FILE_ITEMS),
                item(ui.CHANGE_SHORTCUT, lambda: self._ask_in_background()),
                pystray.Menu.SEPARATOR,
                item(ui.QUIT, lambda: self._icon.stop()),
            ),
        )

    # Called from any thread.

    def show(self, state: State, style: str = "") -> None:
        self._state, self._style = state, style
        if state is not State.IDLE:
            self._result = ""
        self._icon.icon = self._images[state]
        self._refresh()

    def show_result(self, how: str) -> None:
        self._result = ui.result(how)
        self._refresh()

    def show_history(self, entries: list) -> None:
        """entries: (time, text) pairs, newest first."""
        self._recent = list(entries)
        self._refresh()

    def run(self) -> None:
        """Show the icon and block until Quit."""

        def setup(icon: pystray.Icon) -> None:
            icon.visible = True
            icon.notify(ui.how_to_dictate(describe(self._hotkey)), ui.RUNNING)

        self._icon.run(setup)

    def ask_for_shortcut(self, ask: Callable[[str], str | None], tell: Callable[[str], None]):
        """ask: shows the Change shortcut box with some text in it; None if cancelled."""
        answer = ask(friendly(self._hotkey))
        if answer is None:
            return
        try:
            hotkey = parse(answer)
        except ValueError as e:
            tell(str(e))
            return
        self._on_change_hotkey(hotkey)
        self._hotkey = hotkey
        self._refresh()

    # Internals.

    def _ask_in_background(self) -> None:
        """The box has its own window, so it must not hold up the tray's."""

        def run() -> None:
            if self._asking.acquire(blocking=False):
                try:
                    self.ask_for_shortcut(_ask, _tell)
                finally:
                    self._asking.release()

        threading.Thread(target=run, daemon=True).start()

    def _status(self) -> str:
        return ui.status(self._state, self._result, describe(self._hotkey), self._style)

    def refresh(self) -> None:
        self._refresh()

    def call_on_main(self, job: Callable[..., None], *args: object) -> None:
        job(*args)

    def inform(self, title: str, text: str) -> None:
        with self._asking:
            _inform(title, text)

    def _file_item(self, label: str) -> pystray.MenuItem:
        return pystray.MenuItem(
            lambda _: self._label_for(label)[0],
            self._opener(label),
            enabled=lambda _: self._label_for(label)[1],
        )

    def _opener(self, label: str) -> Callable[[], None]:
        # Its own thread: a download asks first, and that box must not hold up the tray.
        return lambda: threading.Thread(target=self._on_open, args=(label,), daemon=True).start()

    def confirm(self, title: str, text: str, yes: str) -> bool:
        with self._asking:
            return _confirm(title, text, yes)

    def _recent_item(self, entry: tuple) -> pystray.MenuItem:
        when, text = entry
        return pystray.MenuItem(ui.recent_label(when, text), lambda: self._on_copy(text))

    def _setting_item(self, key: str) -> pystray.MenuItem:
        return pystray.MenuItem(
            LABELS[key],
            lambda: self._settings.flip(key),
            checked=lambda _: self._settings.is_on(key),
            enabled=lambda _: self._settings.is_available(key),
        )

    def _refresh(self) -> None:
        self._icon.title = f"Jargon — {self._status()}"
        self._icon.update_menu()


def _ask(text: str) -> str | None:
    """A small window like the macOS one: a line of help, a text box, Save and Cancel."""
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title(ui.ASK_TITLE)
    root.resizable(False, False)
    root.attributes("-topmost", True)
    answer: list[str] = []
    frame = ttk.Frame(root, padding=16)
    frame.pack()
    ttk.Label(frame, text=ui.ASK_TEXT, wraplength=320).pack(anchor="w")
    entry = ttk.Entry(frame, width=40)
    entry.insert(0, text)
    entry.pack(fill="x", pady=12)
    buttons = ttk.Frame(frame)
    buttons.pack(anchor="e")

    def save(_event: object = None) -> None:
        answer.append(entry.get())
        root.destroy()

    ttk.Button(buttons, text=ui.SAVE, command=save, default="active").pack(side="left")
    ttk.Button(buttons, text=ui.CANCEL, command=root.destroy).pack(side="left", padx=(8, 0))
    root.bind("<Return>", save)
    root.bind("<Escape>", lambda _: root.destroy())
    root.update_idletasks()
    x = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
    y = (root.winfo_screenheight() - root.winfo_reqheight()) // 3
    root.geometry(f"+{x}+{y}")
    entry.focus_force()
    entry.select_range(0, "end")
    root.mainloop()
    return answer[0] if answer else None


def _inform(title: str, text: str) -> None:
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    messagebox.showinfo(title, text, parent=root)
    root.destroy()


def _confirm(title: str, text: str, yes: str) -> bool:
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    answer = messagebox.askokcancel(title, f"{text}\n\nChoose OK to {yes.lower()}.", parent=root)
    root.destroy()
    return bool(answer)


def _tell(problem: str) -> None:
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    messagebox.showerror(ui.REJECTED, problem, parent=root)
    root.destroy()
