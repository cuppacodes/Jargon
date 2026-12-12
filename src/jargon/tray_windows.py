"""The Windows system-tray icon: draws the shared menu (menu.py) with pystray."""

from __future__ import annotations

import threading
from collections.abc import Callable

import pystray

from jargon import icons, ui
from jargon.daemon import State
from jargon.menu import Item, Menu


class Tray:
    """Draws the menu (menu.Menu) in the tray. Each item runs in its own thread, so a box it
    opens doesn't hold up the tray."""

    asks_permission = False

    def __init__(self, menu: Menu) -> None:
        self._menu = menu
        self._asking = threading.Lock()  # one box at a time
        self._images = {state: icons.microphone(colour) for state, colour in icons.COLOURS.items()}
        # pystray asks for the items each time the menu opens.
        self._icon = pystray.Icon(
            "jargon",
            self._images[State.IDLE],
            "Jargon",
            menu=pystray.Menu(lambda: (self._draw(item) for item in self._menu.view().items)),
        )

    def redraw(self) -> None:
        view = self._menu.view()
        self._icon.icon = self._images[view.state]
        self._icon.title = f"Jargon — {view.status}"
        self._icon.update_menu()

    def post(self, job: Callable[..., None], *args: object) -> None:
        job(*args)

    def inform(self, title: str, text: str) -> None:
        with self._asking:
            _inform(title, text)

    def confirm(self, title: str, text: str, yes: str) -> bool:
        with self._asking:
            return _confirm(title, text, yes)

    def ask(self, title: str, text: str, value: str) -> str | None:
        if not self._asking.acquire(blocking=False):  # already open
            return None
        try:
            return _ask(title, text, value)
        finally:
            self._asking.release()

    def tell(self, title: str, text: str) -> None:
        _tell(title, text)

    def explain_typing(self, always: bool) -> None:
        pass  # Windows needs nothing for typing

    def run(self) -> None:
        """Show the icon and block until Quit."""

        def setup(icon: pystray.Icon) -> None:
            icon.visible = True
            icon.notify(ui.how_to_dictate(self._menu.view().shortcut), ui.RUNNING)

        self._icon.run(setup)

    def quit(self) -> None:
        self._icon.stop()

    def _draw(self, item: Item) -> pystray.MenuItem:
        if item.line:
            return pystray.Menu.SEPARATOR
        if item.children is not None:
            action = pystray.Menu(*map(self._draw, item.children))
        elif item.run:
            action = _in_thread(item.run)
        else:
            action = None
        return pystray.MenuItem(
            item.label,
            action,
            checked=None if item.checked is None else (lambda _, on=item.checked: on),
            enabled=item.enabled,
            default=item.default,
        )


def _in_thread(run: Callable[[], None]) -> Callable[[], None]:
    return lambda: threading.Thread(target=run, daemon=True).start()


def _ask(title: str, text: str, value: str) -> str | None:
    """A small window like the macOS one: a line of help, a text box, Save and Cancel."""
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    root.title(title)
    root.resizable(False, False)
    root.attributes("-topmost", True)
    answer: list[str] = []
    frame = ttk.Frame(root, padding=16)
    frame.pack()
    ttk.Label(frame, text=text, wraplength=320).pack(anchor="w")
    entry = ttk.Entry(frame, width=40)
    entry.insert(0, value)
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


def _tell(title: str, problem: str) -> None:
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    messagebox.showerror(title, problem, parent=root)
    root.destroy()
