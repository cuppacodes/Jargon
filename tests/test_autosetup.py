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


def test_start_at_login_can_be_turned_off_on_linux(monkeypatch, tmp_path):
    monkeypatch.setattr(autosetup, "IS_LINUX", True)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    entry = tmp_path / "autostart" / "jargon.desktop"
    autosetup.set_start_at_login(False)  # nothing to remove yet
    autosetup.set_start_at_login(True)
    assert entry.exists()
    autosetup.set_start_at_login(False)
    assert not entry.exists()


def test_launch_respects_start_at_login(monkeypatch):
    asked = []
    monkeypatch.setattr(autosetup, "IS_LINUX", False)
    monkeypatch.setattr(autosetup, "set_start_at_login", asked.append)
    autosetup.run(5000, start_at_login=False)
    assert asked == [False]
