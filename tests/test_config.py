from pathlib import Path

import pytest

from jargon.config import MODEL, Config, ConfigError, load


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(text)
    return path


def test_missing_file_gives_defaults(tmp_path):
    assert load(tmp_path / "nope.toml") == Config()


def test_partial_file_overrides_only_given_keys(tmp_path):
    config = load(write(tmp_path, "sounds = false\nthreads = 8\n"))
    assert config.sounds is False
    assert config.threads == 8
    assert config.port == Config().port


def test_unknown_key_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="unknown setting"):
        load(write(tmp_path, "colour = 3\n"))


def test_wrong_type_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="threads"):
        load(write(tmp_path, 'threads = "four"\n'))


def test_invalid_output_mode_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="output"):
        load(write(tmp_path, 'output = "telepathy"\n'))


def test_models_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("JARGON_MODELS_DIR", str(tmp_path))
    assert Config().model_path == tmp_path / "parakeet-tdt-0.6b-v2"


def test_auto_type_is_off_until_turned_on(tmp_path):
    assert not Config().types
    assert load(write(tmp_path, 'output = "type"\n')).types


def test_bundled_model_used_when_not_downloaded(monkeypatch, tmp_path):
    import sys

    bundle = tmp_path / "bundle"
    (bundle / "models" / MODEL).mkdir(parents=True)
    (bundle / "models" / MODEL / "config.json").touch()
    monkeypatch.setenv("JARGON_MODELS_DIR", str(tmp_path / "downloads"))
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    assert Config().model_path == bundle / "models" / MODEL


def test_downloaded_model_wins_over_bundled(monkeypatch, tmp_path):
    import sys

    for root in ("downloads", "bundle/models"):
        (tmp_path / root / MODEL).mkdir(parents=True)
        (tmp_path / root / MODEL / "config.json").touch()
    monkeypatch.setenv("JARGON_MODELS_DIR", str(tmp_path / "downloads"))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "bundle"), raising=False)
    assert Config().model_path == tmp_path / "downloads" / MODEL


def test_save_keeps_other_settings(tmp_path):
    from jargon.config import save

    path = write(tmp_path, "phrase_mode = true\nsounds = false\n")
    save({"hotkey": '<ctrl>+"x"', "threads": 2}, path)
    config = load(path)
    assert (config.phrase_mode, config.sounds, config.threads) == (True, False, 2)
    assert config.hotkey == '<ctrl>+"x"'


def test_read_voice_must_be_one_of_the_voices(tmp_path):
    assert load(write(tmp_path, 'read_voice = "p269"\n')).read_voice == "p269"
    with pytest.raises(ConfigError, match="read_voice"):
        load(write(tmp_path, 'read_voice = "alba"\n'))


def test_read_speed_is_kept_in_range_and_saved(tmp_path):
    from jargon.config import save

    path = write(tmp_path, "read_speed = 2\n")
    assert load(path).read_speed == 2
    save({"read_speed": 1.25}, path)
    assert load(path).read_speed == 1.25
    with pytest.raises(ConfigError, match="read_speed"):
        load(write(tmp_path, "read_speed = 3.0\n"))
