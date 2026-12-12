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


@pytest.fixture(autouse=True)
def no_downloads(monkeypatch):
    """No test downloads a model: a test that forgets to replace a download fails instead."""
    import urllib.request

    import huggingface_hub

    def refuse(*args, **kwargs):
        raise RuntimeError("tests never download")

    monkeypatch.setattr(huggingface_hub, "snapshot_download", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)  # GitHub releases


@pytest.fixture(autouse=True)
def no_permission_prompts(monkeypatch):
    """No test asks macOS for the typing permission (it would show a system prompt)."""
    from jargon import output

    monkeypatch.setattr(output, "request_typing_permission", lambda: None)
