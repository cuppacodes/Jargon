from pathlib import Path

import pytest

from jargon.config import Config, ConfigError, load


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(text)
    return path


def test_missing_file_gives_defaults(tmp_path):
    assert load(tmp_path / "nope.toml") == Config()


def test_partial_file_overrides_only_given_keys(tmp_path):
    config = load(write(tmp_path, 'model = "base.en"\nthreads = 8\n'))
    assert config.model == "base.en"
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
    assert Config(engine="whisper", model="base.en").model_path == tmp_path / "base.en"


@pytest.mark.parametrize(("linux", "expected"), [(True, "clipboard"), (False, "type")])
def test_default_output_per_platform(monkeypatch, linux, expected):
    import jargon.config as config_module

    monkeypatch.setattr(config_module, "IS_LINUX", linux)
    assert Config().output == expected


def test_bundled_model_used_when_not_downloaded(monkeypatch, tmp_path):
    import sys

    bundle = tmp_path / "bundle"
    (bundle / "models" / "base.en").mkdir(parents=True)
    (bundle / "models" / "base.en" / "model.bin").touch()
    monkeypatch.setenv("JARGON_MODELS_DIR", str(tmp_path / "downloads"))
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    assert Config(engine="whisper", model="base.en").model_path == bundle / "models" / "base.en"


def test_downloaded_model_wins_over_bundled(monkeypatch, tmp_path):
    import sys

    for root in ("downloads", "bundle/models"):
        (tmp_path / root / "base.en").mkdir(parents=True)
        (tmp_path / root / "base.en" / "model.bin").touch()
    monkeypatch.setenv("JARGON_MODELS_DIR", str(tmp_path / "downloads"))
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "bundle"), raising=False)
    assert (
        Config(engine="whisper", model="base.en").model_path == tmp_path / "downloads" / "base.en"
    )


def test_save_keeps_other_settings(tmp_path):
    from jargon.config import save

    path = write(tmp_path, 'model = "base.en"\nsounds = false\n')
    save({"hotkey": '<ctrl>+"x"', "threads": 2}, path)
    config = load(path)
    assert (config.model, config.sounds, config.threads) == ("base.en", False, 2)
    assert config.hotkey == '<ctrl>+"x"'


def test_parakeet_is_default_and_ignores_whisper_model(monkeypatch, tmp_path):
    monkeypatch.setenv("JARGON_MODELS_DIR", str(tmp_path))
    config = Config(model="base.en")
    assert config.engine == "parakeet"
    assert config.model_path == tmp_path / "parakeet-tdt-0.6b-v2"


def test_unknown_engine_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="engine"):
        load(write(tmp_path, 'engine = "telepathy"\n'))
