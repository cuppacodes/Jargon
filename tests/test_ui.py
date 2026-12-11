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


def test_download_items_name_their_size():
    from jargon import optional, ui

    assert [ui.model_item(m.name, m.size, "absent")[0] for m in optional.MODELS.values()] == [
        "Download rewriter: faster (0.55 GB)…",
        "Download rewriter: better (1.5 GB)…",
        "Download translator (90 MB)…",
    ]
