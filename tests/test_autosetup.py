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


def test_style_shortcuts_are_added_and_removed(monkeypatch):
    from jargon import autosetup

    folder = autosetup.GNOME_FOLDER
    store = {"list": str([f"{folder}jargon/", f"{folder}jargon-style-old/"])}
    calls = []

    def gsettings(*args):
        calls.append(args)
        if args[:3] == ("get", autosetup.GNOME_SCHEMA, "custom-keybindings"):
            return store["list"]
        if args[:3] == ("set", autosetup.GNOME_SCHEMA, "custom-keybindings"):
            store["list"] = args[3]
        return ""

    monkeypatch.setattr(autosetup, "IS_LINUX", True)
    monkeypatch.setattr(autosetup.shutil, "which", lambda name: "/usr/bin/gsettings")
    monkeypatch.setattr(autosetup, "_gsettings", gsettings)
    autosetup.set_style_shortcuts(47811, {"<ctrl>+<alt>+e": "email"})
    assert store["list"] == str([f"{folder}jargon/", f"{folder}jargon-style-email/"])
    email = f"{autosetup.GNOME_SCHEMA}.custom-keybinding:{folder}jargon-style-email/"
    assert ("set", email, "binding", "<Control><Alt>e") in calls
    assert ("set", email, "command", autosetup.toggle_command(47811, "style email")) in calls
    old = f"{autosetup.GNOME_SCHEMA}.custom-keybinding:{folder}jargon-style-old/"
    assert ("reset-recursively", old) in calls


def test_gnome_gets_a_shortcut_for_each_command(monkeypatch):
    settings = {}

    def gsettings(action, schema, key=None, value=None):
        if action == "set":
            settings[(schema, key)] = value
        return settings.get((schema, key), "@as []" if key == "custom-keybindings" else "")

    monkeypatch.setattr(autosetup.shutil, "which", lambda name: "/usr/bin/gsettings")
    monkeypatch.setattr(autosetup, "_gsettings", gsettings)
    again = f"{autosetup.GNOME_SCHEMA}.custom-keybinding:{autosetup.GNOME_FOLDER}jargon-again/"
    settings[(again, "binding")] = "<Super>a"  # changed by the user: kept
    autosetup._setup_gnome_shortcut(5000)
    bindings = {s.split(":")[1]: v for (s, k), v in settings.items() if k == "binding"}
    commands = {s.split(":")[1]: v for (s, k), v in settings.items() if k == "command"}
    assert bindings == {
        f"{autosetup.GNOME_FOLDER}jargon/": "<Control><Alt>j",
        f"{autosetup.GNOME_FOLDER}jargon-again/": "<Super>a",
        f"{autosetup.GNOME_FOLDER}jargon-note/": "<Control><Alt>n",
    }
    assert all("/dev/tcp/127.0.0.1/5000" in c for c in commands.values()) and len(commands) == 3
