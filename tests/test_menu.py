"""The menu every system shows, tested once with a fake screen."""

from datetime import datetime

from fakes import FakeScreen, find, labels, make_menu

from jargon import downloads, ui
from jargon.daemon import NORMAL, Job, State
from jargon.hotkey import describe, friendly
from jargon.output import Delivered

KEYS = describe("<ctrl>+<alt>+j")


def test_the_menu_in_order():
    menu = make_menu()
    assert labels(menu.view().items) == [
        f"Ready — press {KEYS} to dictate",
        f"Start dictation ({KEYS})",
        "Recent",
        "Type for me",
        "Type as I pause (may be less accurate)",
        "Keep recent dictations",
        "Start at login",
        "Voice filter",
        "Read aloud",
        "Insights",
        "Custom instructions…",
        "Edit styles…",
        "Edit vocabulary…",
        "Open notes folder",
        "Download rewriter: faster (0.55 GB)…",
        "Download rewriter: better (1.5 GB)…",
        "Download translator (90 MB)…",
        "Use the faster rewriter",
        "Change shortcut…",
        "Quit Jargon",
    ]
    assert sum(item.line for item in menu.view().items) == 4


def test_only_a_system_that_asks_permission_has_permissions():
    class Mac(FakeScreen):
        asks_permission = True

    menu = make_menu(Mac)
    find(menu, ui.PERMISSIONS).run()
    assert menu.screen.explained == [True]
    assert ui.PERMISSIONS not in labels(make_menu().view().items)


def test_the_menu_follows_the_dictation():
    menu = make_menu()
    service, daemon = menu.service, menu.service.daemon
    toggle = lambda: menu.view().items[1]  # noqa: E731
    daemon.state, daemon.job = State.RECORDING, Job(style="email")
    assert menu.view().status == f"Recording (email)… press {KEYS} to stop"
    assert toggle().label == f"Stop dictation ({KEYS})" and toggle().enabled
    daemon.state = State.TRANSCRIBING
    assert not toggle().enabled
    service.result, daemon.state = Delivered.COPIED, State.IDLE
    assert menu.view().status == ui.RESULTS[Delivered.COPIED]
    service.result, daemon.state, daemon.job = "", State.RECORDING, NORMAL
    assert menu.view().status.startswith("Recording…")
    menu.changed()
    assert menu.screen.redraws == 1


def test_items_do_what_they_say():
    menu = make_menu()
    for label in ("Start dictation", "Custom instructions…", "Edit vocabulary…"):
        [item] = [i for i in menu.view().items if i.label.startswith(label)]
        item.run()
    find(menu, "Open notes folder").run()
    find(menu, "Download translator (90 MB)…").run()
    find(menu, "Quit Jargon").run()
    assert menu.service.calls == [
        "toggle",
        "styles",
        "vocabulary",
        "notes",
        ("download", "translator"),
    ]
    assert menu.screen.quit_called and find(menu, "Quit Jargon").key == "q"


def test_download_items_follow_the_service():
    menu = make_menu()
    menu.service.status[downloads.LARGE] = 42
    menu.service.status[downloads.TRANSLATOR] = "installed"
    downloading = find(menu, "Downloading rewriter: better… 42%")
    assert not downloading.enabled
    assert find(menu, "Remove translator (90 MB)…").enabled


def test_recent_lists_dictations_and_copies_one():
    menu = make_menu()
    recent = find(menu, "Recent")
    assert recent.children == () and not recent.enabled
    menu.service.history.add("first", datetime(2026, 1, 1, 9, 40))
    menu.service.history.add("second", datetime(2026, 1, 1, 9, 41))
    recent = find(menu, "Recent")
    assert labels(recent.children) == ["09:41  second", "09:40  first"] and recent.enabled
    recent.children[1].run()
    assert menu.service.calls == [("copy", "first")]


def test_settings_have_checkmarks_and_save():
    menu = make_menu()

    def states():
        return [i.checked for i in menu.view().items if i.checked is not None][:4]

    assert states() == [False, False, False, False]  # start at login, too, until ticked
    assert not find(menu, "Type as I pause (may be less accurate)").enabled
    find(menu, "Type for me").run()
    assert find(menu, "Type as I pause (may be less accurate)").enabled
    assert menu.screen.explained == [False]  # what typing needs
    for label in ("Type as I pause (may be less accurate)", "Keep recent dictations"):
        find(menu, label).run()
    find(menu, "Start at login").run()
    assert states() == [True, True, True, True]
    assert menu.saved == {
        "output": "type",
        "phrase_mode": True,
        "history": True,
        "start_at_login": True,
    }
    find(menu, "Type for me").run()  # off again: nothing more to explain
    assert menu.screen.explained == [False]


def test_change_shortcut():
    menu = make_menu()
    menu.screen.answers = ["ctrl+shift+k", "ctrl+esc", None]
    find(menu, "Change shortcut…").run()
    assert (
        menu.screen.asked == [friendly("<ctrl>+<alt>+j")]
        and menu.keys["hotkey"] == "<ctrl>+<shift>+k"
    )
    assert menu.view().shortcut == describe("<ctrl>+<shift>+k")
    find(menu, "Change shortcut…").run()  # a key Jargon can't use
    find(menu, "Change shortcut…").run()  # cancelled
    assert len(menu.screen.told) == 1 and menu.keys["hotkey"] == "<ctrl>+<shift>+k"


def test_a_shortcut_the_system_refuses_is_reported():
    menu = make_menu()

    def refuse(hotkey):
        raise RuntimeError("macOS said no")

    menu._change_hotkey = refuse
    menu.screen.answers = ["ctrl+shift+k"]
    find(menu, "Change shortcut…").run()
    assert menu.screen.told == ["macOS said no"] and menu.view().shortcut == KEYS


def test_no_shortcut():
    menu = make_menu(hotkey="")
    assert menu.view().status == "Ready" and menu.view().items[1].label == "Start dictation"
    menu.screen.answers = [None]
    find(menu, "Change shortcut…").run()
    assert menu.screen.asked == [friendly("<ctrl>+<alt>+j")]


def test_what_the_service_asks_goes_to_the_screen():
    menu, ran = make_menu(), []
    menu.changed()
    menu.call_on_main(ran.append, 1)
    assert menu.screen.redraws == 1 and ran == [1]


def test_downloads_ask_first_and_say_when_they_are_done():
    menu = make_menu()
    find(menu, "Download translator (90 MB)…").run()
    assert menu.screen.confirmed == [("Download the translator?", "Download")]
    assert menu.service.calls == [("download", "translator")]
    assert menu.screen.informed == ["The translator is downloaded"]
    menu.screen.confirm = lambda title, text, yes: False
    find(menu, "Download rewriter: better (1.5 GB)…").run()  # cancelled
    assert menu.service.calls == [("download", "translator")]


def test_what_a_download_box_says():
    assert "US$1M" in ui.MODELS[downloads.TRANSLATOR].about
    assert "Software Mansion" in ui.MODELS[downloads.TRANSLATOR].about
    assert "1.5 GB" in ui.MODELS[downloads.LARGE].about
    assert ui.remove_text(downloads.SMALL).endswith("With one rewriter, styles use that one.")
    assert ui.remove_text(downloads.TRANSLATOR).endswith("download it again from this menu.")
    assert ui.fetched(downloads.LARGE, True)[0] == "The rewriter: better is downloaded"
    assert ui.fetched(downloads.LARGE, False)[0] == "Could not download the rewriter: better"


def test_removing_a_download_asks_first():
    menu = make_menu()
    _install_voice()
    menu.service.status[downloads.VOICE] = "installed"
    voice_filter(menu)[-1].run()
    assert menu.screen.confirmed == [("Remove the voice filter?", "Remove")]
    assert menu.service.calls == [("remove", "voice")]


def test_nothing_happens_while_downloading():
    menu = make_menu()
    menu.service.status[downloads.TRANSLATOR] = 10
    menu.download(downloads.TRANSLATOR)
    assert menu.screen.confirmed == [] and menu.service.calls == []


def voice_filter(menu):
    return find(menu, ui.VOICE_FILTER).children


def test_the_voice_filter_waits_for_its_download(monkeypatch):

    menu = make_menu()
    assert labels(voice_filter(menu)) == [
        "Hear only my voice",
        "Learn my voice…",
        "Forget my voice",
        "Download voice filter (29 MB)…",
    ]
    assert [item.enabled for item in voice_filter(menu)] == [False, False, False, True]
    _install_voice()
    assert [item.enabled for item in voice_filter(menu)] == [False, True, False, True]


def test_learning_the_voice_turns_the_filter_on(monkeypatch):
    from jargon import voice

    _install_voice()
    menu = make_menu()
    learned = []
    monkeypatch.setattr(
        menu.service, "learn_voice", lambda audio: learned.append(audio) or voice.save(_print())
    )
    voice_filter(menu)[1].run()
    assert learned == ["the passage"] and menu.saved == {"only_my_voice": True}
    hear, learned, learn_again, forget, _ = voice_filter(menu)
    assert hear.checked and hear.enabled and forget.enabled
    assert learned.label == "Learns from your dictations" and not learned.enabled
    assert learn_again.label == "Learn my voice again…"
    assert menu.screen.informed == [ui.LEARNED[0]]

    forget.run()
    assert voice.load() is None and menu.saved == {"only_my_voice": False}


def test_too_little_reading_changes_nothing(monkeypatch):

    _install_voice()
    menu = make_menu()
    monkeypatch.setattr(menu.service, "record_voice", lambda: lambda: "a cough")
    voice_filter(menu)[1].run()
    assert menu.screen.told == [ui.TOO_LITTLE[1]] and menu.saved == {}


def test_cancelling_the_reading_still_stops_recording(monkeypatch):

    _install_voice()
    menu = make_menu()
    stopped = []
    monkeypatch.setattr(menu.service, "record_voice", lambda: lambda: stopped.append(1))
    monkeypatch.setattr(menu.screen, "confirm", lambda title, text, yes: False)
    voice_filter(menu)[1].run()
    assert stopped == [1] and not any(
        c[0] == "learn" for c in menu.service.calls if isinstance(c, tuple)
    )


def _install_voice():
    """A stand-in model file, in the test's own models folder."""
    from jargon import downloads

    downloads.VOICE.folder().mkdir(parents=True)
    (downloads.VOICE.folder() / downloads.VOICE.files[0]).write_bytes(b"")


def _print():
    import numpy as np

    from jargon.voice import Voiceprint

    return Voiceprint(np.ones(512) / np.sqrt(512), np.zeros(512))


def test_the_menu_says_how_much_it_has_learned():
    assert ui.learned(30) == "Learned from under a minute of dictation"
    assert ui.learned(150) == "Learned from 2 min of dictation"


def test_the_faster_rewriter_can_be_chosen_once_both_are_downloaded():
    from jargon import downloads

    menu = make_menu()
    faster = lambda: find(menu, "Use the faster rewriter")  # noqa: E731
    for size in (downloads.SMALL, downloads.LARGE):
        assert not faster().enabled
        for name in size.files:
            (size.folder() / name).parent.mkdir(parents=True, exist_ok=True)
            (size.folder() / name).write_text("x")
    assert faster().enabled and not faster().checked
    faster().run()
    assert faster().checked and menu.saved == {"faster_rewriter": True}


def read_aloud(menu):
    """The Read aloud submenu without its lines: read, two voices, five speeds, download."""
    return [item for item in find(menu, ui.READ_ALOUD).children if not item.line]


def test_read_aloud_waits_for_its_download():
    menu = make_menu()
    read, man, woman, *speeds, download = read_aloud(menu)
    assert read.label == f"Read selection ({describe('<ctrl>+<alt>+r')})" and not read.enabled
    assert [man.label, woman.label] == ["Newcastle man", "Newcastle woman"]
    assert not man.enabled and man.checked and not woman.checked
    assert [s.label for s in speeds] == [
        "0.75× speed",
        "Normal speed",
        "1.25× speed",
        "1.5× speed",
        "2× speed",
    ]
    assert [s.checked for s in speeds] == [False, True, False, False, False]
    assert download.label == "Download read-aloud model (145 MB)…"
    download.run()
    assert menu.service.calls == [("download", "reader")]


def test_read_aloud_reads_and_chooses_its_voice(tmp_path):
    from jargon import downloads

    downloads.READER.folder().mkdir(parents=True)
    for name in downloads.READER.files:
        (downloads.READER.folder() / name).write_bytes(b"")
    menu = make_menu()
    read, _, woman, *speeds, _ = read_aloud(menu)
    read.run()
    woman.run()
    speeds[3].run()
    assert menu.service.calls == ["read"]
    assert menu._settings.config.read_voice == "p269"
    assert menu.saved == {"read_voice": "p269", "read_speed": 1.5}
    assert read_aloud(menu)[2].checked and read_aloud(menu)[6].checked
    menu.service.reader.reading = True
    assert read_aloud(menu)[0].label.startswith("Stop reading")


def test_insights_are_off_until_ticked_and_reset_asks_first():
    menu = make_menu()
    keep, show, reset = find(menu, ui.INSIGHTS).children
    assert keep.label == "Keep insights" and not keep.checked and not show.enabled
    keep.run()
    keep, show, _ = find(menu, ui.INSIGHTS).children
    assert keep.checked and show.enabled and menu.saved == {"insights": True}
    show.run()
    menu.screen.confirm = lambda title, text, yes: False
    reset.run()
    menu.screen.confirm = lambda title, text, yes: True
    reset.run()
    assert menu.service.calls == ["insights", "reset insights"]
