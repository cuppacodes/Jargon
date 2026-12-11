from jargon import autosetup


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
    autosetup.run(start_at_login=False)
    assert asked == [False]


class FakeGnome:
    """gsettings, as far as Jargon's shortcuts go."""

    def __init__(self, monkeypatch, **bindings):
        self.settings = {}
        for folder, binding in bindings.items():
            self.settings[(self.schema(folder.replace("_", "-")), "binding")] = binding
        self.settings[(autosetup.GNOME_SCHEMA, "custom-keybindings")] = str(
            [f"{autosetup.GNOME_FOLDER}{f.replace('_', '-')}/" for f in bindings]
            + [f"{autosetup.GNOME_FOLDER}custom0/"]  # someone else's
        )
        from jargon import hotkey

        monkeypatch.setattr(autosetup, "IS_LINUX", True)
        monkeypatch.setitem(hotkey.NAMES, "<alt>", "Alt")  # as on Linux
        monkeypatch.setitem(hotkey.NAMES, "<cmd>", "Super")
        monkeypatch.setattr(autosetup.shutil, "which", lambda name: "/usr/bin/gsettings")
        monkeypatch.setattr(autosetup, "_gsettings", self)

    @staticmethod
    def schema(folder):
        return f"{autosetup.GNOME_SCHEMA}.custom-keybinding:{autosetup.GNOME_FOLDER}{folder}/"

    def __call__(self, action, schema, key=None, value=None):
        if action == "set":
            self.settings[(schema, key)] = value
        elif action == "reset-recursively":
            self.settings = {k: v for k, v in self.settings.items() if k[0] != schema}
        return self.settings.get((schema, key), "")

    def folders(self):
        paths = eval(self.settings[(autosetup.GNOME_SCHEMA, "custom-keybindings")])
        return [p.removeprefix(autosetup.GNOME_FOLDER).strip("/") for p in paths]


def test_each_key_combination_gets_one_shortcut(monkeypatch):
    gnome = FakeGnome(monkeypatch, jargon="<Control><Alt>j", jargon_style_email="<Super>e")
    autosetup.set_shortcuts(5000, ["<ctrl>+<alt>+j", "<ctrl>+<shift>+<space>"])
    assert gnome.folders() == ["custom0", "jargon-key-ctrl-alt-j", "jargon-key-ctrl-shift-space"]
    space = gnome.schema("jargon-key-ctrl-shift-space")
    assert gnome.settings[(space, "binding")] == "<Control><Shift>space"
    assert gnome.settings[(space, "command")] == autosetup.toggle_command(
        5000, "key ctrl+shift+space"
    )
    assert (gnome.schema("jargon"), "binding") not in gnome.settings  # the old ones are gone


def test_shortcuts_changed_in_gnome_are_kept_once(monkeypatch, tmp_path):
    from jargon import config as cfg

    gnome = FakeGnome(monkeypatch, jargon="<Super>d", jargon_again="<Control><Alt>h")
    saved = []
    monkeypatch.setattr(autosetup, "save", saved.append)
    config = autosetup.import_gnome_shortcuts(cfg.Config())
    assert config.hotkey == "<cmd>+d" and saved == [{"hotkey": "<cmd>+d"}]  # again: the default
    autosetup.set_shortcuts(5000, ["<cmd>+d"])
    assert autosetup.import_gnome_shortcuts(cfg.Config()) == cfg.Config()
    assert "jargon" not in gnome.folders()
