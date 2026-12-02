from types import SimpleNamespace

from susurro import player
from susurro.config import Settings

SPANISH = "El perro corre por el parque y los niños juegan con una pelota."


def job(**settings):
    s = Settings(**settings)
    source, lang = player.resolve_languages(SPANISH, s)
    return SimpleNamespace(text=SPANISH, settings=s, source=source, lang=lang)


def test_resolve_languages():
    assert player.resolve_languages(SPANISH, Settings()) == ("es", "es")
    assert player.resolve_languages(SPANISH, Settings(language="en")) == ("es", "en")
    assert player.resolve_languages(SPANISH, Settings(input_language="pt")) == ("pt", "pt")


def test_needs_rewrite():
    j = job(mode="read")
    assert not player.needs_rewrite(j, Settings(mode="read", speed=1.5))
    assert not player.needs_rewrite(j, Settings(mode="read", detail="deep"))
    assert player.needs_rewrite(j, Settings(mode="narrate"))
    assert player.needs_rewrite(j, Settings(mode="read", language="en"))  # now a translation

    j = job(mode="narrate")
    assert player.needs_rewrite(j, Settings(mode="narrate", detail="deep"))
    assert player.needs_rewrite(j, Settings(mode="narrate", language="pt"))
    assert not player.needs_rewrite(j, Settings(mode="narrate", engine="say"))


def test_estimate_words():
    timings = player._estimate_words("one two three", 1.3)
    assert [(start, end) for _, start, end in timings] == [(0, 3), (4, 7), (8, 13)]
    assert timings[0][0] == 0
    assert all(a[0] < b[0] for a, b in zip(timings, timings[1:]))
