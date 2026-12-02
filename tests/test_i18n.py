import pytest

from susurro import i18n


@pytest.mark.parametrize("text, lang", [
    ("The quick brown fox jumps over the lazy dog and runs into the forest.", "en"),
    ("El perro corre por el parque y los niños juegan con una pelota.", "es"),
    ("O cachorro corre pelo parque e as crianças brincam com uma bola.", "pt"),
    ("¿Dónde está la estación?", "es"),
    ("Você não sabe o que é isso.", "pt"),
])
def test_detect(text, lang):
    assert i18n.detect(text) == lang


@pytest.mark.parametrize("text", [
    "Hello, we will enhance the following feature.",
    "Will you tell me all about the hello world thing?",
    "I think we should enhance it, it will be good.",
])
def test_spelling_hints_never_count_against_english(text):
    # ll and nh are Spanish/Portuguese hints that also occur in English words.
    assert i18n.detect(text) == "en"


def test_no_markers_uses_unambiguous_characters_then_fallback():
    assert i18n.detect("Mañana") == "es"
    assert i18n.detect("Coração") == "pt"
    assert i18n.detect("Xyz", fallback="pt") == "pt"


def test_every_ui_string_exists_in_every_language():
    keys = {lang: set(strings) for lang, strings in i18n.STRINGS.items()}
    assert set(keys) == {"en", "es", "pt"}
    assert keys["es"] == keys["en"] == keys["pt"]


def test_t_falls_back_to_english():
    key = next(iter(i18n.STRINGS["en"]))
    assert i18n.t("fr", key) == i18n.STRINGS["en"][key]
