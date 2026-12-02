import pytest

from susurro import config


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """Never touch the real settings file, and make the system UI language fixed."""
    path = tmp_path / "settings.json"
    monkeypatch.setattr(config, "CONFIG_PATH", path)
    monkeypatch.setattr(config, "system_language", lambda: "en")
    return path
