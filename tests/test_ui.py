def test_status_shows_a_style_while_recording():
    from jargon import ui
    from jargon.daemon import State

    assert ui.status(State.RECORDING, "", "Ctrl+Alt+J", "email").startswith("Recording (email)…")
    assert ui.status(State.RECORDING, "", "Ctrl+Alt+J", "default").startswith("Recording…")
    assert ui.result("styles.toml: oops") == "styles.toml: oops"
