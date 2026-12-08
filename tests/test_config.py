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
    assert Config(model="base.en").model_path == tmp_path / "base.en"


@pytest.mark.parametrize(("linux", "expected"), [(True, "clipboard"), (False, "type")])
def test_default_output_per_platform(monkeypatch, linux, expected):
    import jargon.config as config_module

    monkeypatch.setattr(config_module, "IS_LINUX", linux)
    assert Config().output == expected
