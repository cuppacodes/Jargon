def test_status_shows_a_style_while_recording():
    from jargon import ui
    from jargon.daemon import State

    assert ui.status(State.RECORDING, "", "Ctrl+Alt+J", "email").startswith("Recording (email)…")
    assert ui.status(State.RECORDING, "", "Ctrl+Alt+J", "default").startswith("Recording…")
    assert ui.result("styles.toml: oops") == "styles.toml: oops"


def test_rewriting_has_a_status_and_colour():
    from jargon import ui
    from jargon.daemon import State

    assert ui.status(State.REWRITING, "", "Ctrl+Alt+J") == "Rewriting…"
    assert len(set(ui.COLOURS.values())) == len(State)


def test_download_items_are_in_every_menu():
    from jargon import ui

    downloads = [ui.DOWNLOAD_SMALL, ui.DOWNLOAD_LARGE, ui.DOWNLOAD_TRANSLATOR]
    assert all(item in ui.FILE_ITEMS for item in downloads)
    assert "0.55 GB" in ui.DOWNLOAD_SMALL and "1.5 GB" in ui.DOWNLOAD_LARGE
