"""Stand-ins for the service and a screen, for testing the menu on any system."""

from types import SimpleNamespace

from jargon import downloads
from jargon.config import Config
from jargon.daemon import NORMAL, State
from jargon.history import History
from jargon.menu import Menu
from jargon.settings import Settings


class FakeService:
    """Keeps what the menu asked it to do; downloads' states are in `status`, by model."""

    def __init__(self):
        self.calls = []
        self.status = {model: "absent" for model in downloads.ALL.values()}
        self.daemon = SimpleNamespace(state=State.IDLE, job=NORMAL)
        self.result = ""
        self.history = History(on=True)
        self.insights = SimpleNamespace(
            show=lambda: self.calls.append("insights"),
            reset=lambda: self.calls.append("reset insights"),
        )
        self.reader = SimpleNamespace(reading=False)
        self.hotkeys = {"read": "<ctrl>+<alt>+r"}

    def toggle(self):
        self.calls.append("toggle")

    def read(self):
        self.calls.append("read")

    def copy(self, text):
        self.calls.append(("copy", text))

    def edit_styles(self):
        self.calls.append("styles")

    def edit_vocabulary(self):
        self.calls.append("vocabulary")

    def open_notes(self):
        self.calls.append("notes")

    def download_status(self, model):
        return self.status[model]

    def fetch(self, model, done):
        self.calls.append(("download", model.key))
        done(True)

    def remove(self, model):
        self.calls.append(("remove", model.key))

    def record_voice(self):
        self.calls.append("record")
        return lambda: "the passage"

    def learn_voice(self, audio):
        self.calls.append(("learn", audio))
        if audio != "the passage":
            raise ValueError("too little speech")


class FakeScreen:
    """Answers the shortcut box from `answers`; keeps everything else it is asked."""

    asks_permission = False

    def __init__(self, menu):
        self.redraws, self.answers, self.asked, self.told = 0, [], [], []
        self.explained, self.informed, self.confirmed, self.quit_called = [], [], [], False

    def redraw(self):
        self.redraws += 1

    def post(self, job, *args):
        job(*args)

    def inform(self, title, text):
        self.informed.append(title)

    def confirm(self, title, text, yes):
        self.confirmed.append((title, yes))
        return True

    def ask(self, title, text, value):
        self.asked.append(value)
        return self.answers.pop(0)

    def tell(self, title, text):
        self.told.append(text)

    def explain_typing(self, always):
        self.explained.append(always)

    def run(self):
        pass

    def quit(self):
        self.quit_called = True


def make_menu(screen=FakeScreen, hotkey="<ctrl>+<alt>+j"):
    """A Menu on a fake service. menu.keys holds the shortcut, menu.saved the settings saved."""
    keys, saved, service = {"hotkey": hotkey}, {}, FakeService()

    def change(new):
        keys["hotkey"] = new

    settings = Settings(Config(), lambda config: None, lambda on: None, saved.update)
    menu = Menu(service, settings, lambda: keys["hotkey"], change, screen)
    menu.keys, menu.saved, menu.service = keys, saved, service
    return menu


def labels(items):
    return [item.label for item in items if not item.line]


def find(menu, label):
    [item] = [item for item in menu.view().items if item.label == label]
    return item
