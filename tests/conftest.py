import pytest


@pytest.fixture(autouse=True)
def private_folders(monkeypatch, tmp_path):
    """No test reads or changes the user's own config, data or downloaded models."""
    home = tmp_path / "jargon-home"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / "data"))
    monkeypatch.setenv("APPDATA", str(home / "config"))
    monkeypatch.setenv("LOCALAPPDATA", str(home / "data"))
    monkeypatch.setenv("JARGON_MODELS_DIR", str(home / "models"))
