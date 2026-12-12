def test_status_shows_a_style_while_recording():
    from jargon import ui
    from jargon.daemon import State

    assert ui.status(State.RECORDING, "", "Ctrl+Alt+J", "email").startswith("Recording (email)…")
    assert ui.status(State.RECORDING, "", "Ctrl+Alt+J", "default").startswith("Recording…")
    assert ui.result("styles.toml: oops") == "styles.toml: oops"


def test_rewriting_has_a_status_and_colour():
    from jargon import icons, ui
    from jargon.daemon import State

    assert ui.status(State.REWRITING, "", "Ctrl+Alt+J") == "Rewriting…"
    assert len(set(icons.COLOURS.values())) == len(State)


def test_download_items_name_their_size():
    from jargon import downloads, ui

    models = (downloads.SMALL, downloads.LARGE, downloads.TRANSLATOR)
    assert [ui.model_item(m, "absent")[0] for m in models] == [
        "Download rewriter: faster (0.55 GB)…",
        "Download rewriter: better (1.5 GB)…",
        "Download translator (90 MB)…",
    ]
