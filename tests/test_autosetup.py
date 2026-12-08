from jargon import autosetup


def test_binding_added_once():
    path = autosetup.GNOME_PATH
    assert autosetup.with_binding("@as []", path) == f"['{path}']"
    assert autosetup.with_binding(f"['/other/', '{path}']", path) is None
    assert autosetup.with_binding("['/other/']", path) == f"['/other/', '{path}']"


def test_autostart_entry_quotes_paths_with_spaces():
    entry = autosetup.autostart_entry("/home/me/My Apps/Jargon.AppImage")
    assert 'Exec="/home/me/My Apps/Jargon.AppImage"' in entry


def test_toggle_command_uses_configured_port():
    assert "/dev/tcp/127.0.0.1/5000" in autosetup.toggle_command(5000)


def test_launcher_prefers_appimage(monkeypatch):
    monkeypatch.setenv("APPIMAGE", "/apps/Jargon.AppImage")
    assert autosetup.launcher() == "/apps/Jargon.AppImage"
