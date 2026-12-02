import json
from dataclasses import dataclass

from susurro import config
from susurro.config import Settings


def write(path, data):
    path.write_text(json.dumps(data))


def test_missing_file_gives_defaults(isolated_settings):
    assert config.load() == Settings().normalize()
    assert not isolated_settings.exists()


def test_corrupt_file_gives_defaults(isolated_settings):
    isolated_settings.write_text("{not json")
    assert config.load() == Settings().normalize()
    write(isolated_settings, ["a", "list"])
    assert config.load() == Settings().normalize()


def test_save_writes_only_changes(isolated_settings):
    s = Settings().normalize()
    s.mode = "podcast"
    s.voices["edge"]["es"] = "es-MX-DaliaNeural"
    config.save(s)
    assert json.loads(isolated_settings.read_text()) == {
        "version": config.VERSION,
        "mode": "podcast",
        "voices": {"edge": {"es": "es-MX-DaliaNeural"}},
    }
    assert config.load() == s


def test_new_default_reaches_saved_settings(isolated_settings, monkeypatch):
    s = Settings().normalize()
    s.mode = "narrate"
    config.save(s)

    @dataclass
    class NewDefaults(Settings):  # the next release changes a default
        detail: str = "deep"

    monkeypatch.setattr(config, "Settings", NewDefaults)
    loaded = config.load()
    assert (loaded.mode, loaded.detail) == ("narrate", "deep")


def test_unversioned_file_is_migrated(isolated_settings):
    full = {
        "mode": "narrate", "speed": 1.0, "engine": "edge", "input_language": "auto",
        "language": "es", "ui_language": "en",
        "voices": {"edge": {"es": "es-MX-DaliaNeural", "en": "en-US-AvaMultilingualNeural",
                            "pt": "pt-BR-FranciscaNeural"},
                   "say": {"es": "Mónica", "en": "Samantha", "pt": "Luciana"}},
        "partners": {}, "model": Settings.model, "detail": "extended", "hotkey": "ctrl+s",
        "panel_settings": True, "panel_transcript": True,
    }
    write(isolated_settings, full)
    s = config.load()
    assert (s.mode, s.language, s.detail, s.panel_settings) == ("narrate", "es", "extended", True)
    assert json.loads(isolated_settings.read_text()) == {
        "version": config.VERSION, "mode": "narrate", "language": "es",
        "voices": {"edge": {"es": "es-MX-DaliaNeural"}},
        "detail": "extended", "panel_settings": True,
    }


def test_versioned_file_is_not_rewritten(isolated_settings):
    write(isolated_settings, {"version": config.VERSION, "speed": 1.0})
    config.load()
    assert json.loads(isolated_settings.read_text()) == {"version": config.VERSION, "speed": 1.0}


def test_legacy_fields(isolated_settings):
    write(isolated_settings, {"mode": "narrar", "minutes": 5, "voice": "es-AR-ElenaNeural"})
    s = config.load()
    assert s.mode == "narrate"
    assert s.detail == "extended"
    assert s.voices["edge"]["es"] == "es-AR-ElenaNeural"


def test_normalize_drops_invalid_values(isolated_settings):
    write(isolated_settings, {
        "version": config.VERSION, "mode": "shout", "detail": "huge", "engine": "festival",
        "language": "fr", "ui_language": "de", "hotkey": "cmd+c", "unknown_key": 1,
        "voices": {"edge": {"es": "not-a-voice"}},
        "partners": {"edge": {"en": "en-US-GuyNeural", "es": "nope"}, "festival": {}},
    })
    s = config.load()
    assert (s.mode, s.detail, s.engine, s.language, s.ui_language, s.hotkey) == \
        ("read", "summary", "edge", "auto", "en", config.DEFAULT_HOTKEY)
    assert s.voices["edge"]["es"] == config.DEFAULT_VOICES["edge"]["es"]
    assert s.partners == {"edge": {"en": "en-US-GuyNeural"}}


def test_voice_catalog_is_consistent():
    for engine, per_lang in config.DEFAULT_VOICES.items():
        for lang, voice in per_lang.items():
            assert voice in config.VOICES[engine][lang]
    for per_lang in config.VOICES["edge"].values():
        for _, partner in per_lang.values():
            assert any(partner in voices for voices in config.VOICES["edge"].values())
