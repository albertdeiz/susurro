import pytest

from susurro import hotkey


@pytest.mark.parametrize("spec, expected", [
    ("Ctrl + S", "ctrl+s"),
    ("control+alt+space", "ctrl+option+space"),
    ("command+shift+k", "cmd+shift+k"),
    ("ctrl+ctrl+s", "ctrl+s"),
])
def test_validate_normalizes(spec, expected):
    assert hotkey.validate(spec) == expected


@pytest.mark.parametrize("spec", [
    "", "s", "shift+s",      # the tap swallows the shortcut: it needs ctrl, option or cmd
    "cmd+c", "command+c",    # what the hotkey itself sends to copy the selection
    "ctrl+nope", "hyper+s",
])
def test_validate_rejects(spec):
    with pytest.raises(ValueError):
        hotkey.validate(spec)


def test_presets_are_valid():
    for spec in hotkey.PRESETS:
        assert hotkey.validate(spec) == spec


def test_parse_and_pretty():
    flags, keycode = hotkey.parse("ctrl+s")
    assert flags == hotkey.MODIFIERS["ctrl"]
    assert keycode == hotkey.KEYCODES["s"]
    assert hotkey.pretty("ctrl+option+space") == "⌃⌥Space"
