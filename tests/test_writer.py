from susurro import writer
from susurro.config import Settings
from susurro.writer import Utterance


def utterances(chunks, mode="narrate"):
    return list(writer._lines_to_utterances(iter(chunks), mode))


def test_first_utterance_is_cut_at_its_first_sentence_end():
    # Claude streams small chunks: the cut happens before the line's newline arrives.
    out = utterances(["This is the first sentence of it. And this is ", "the rest.\nNext line."])
    assert [u.text for u in out] == [
        "This is the first sentence of it.", "And this is the rest.", "Next line."]


def test_first_cut_waits_for_a_minimum_length():
    out = utterances(["Short. Then a longer second sentence here. Rest"])
    assert out[0].text == "Short. Then a longer second sentence here."


def test_podcast_lines_keep_their_speaker():
    out = utterances(["A: Welcome to the show, today we talk about bees. They ", "dance.\n",
                      "**B:** Really?\n", "B： Tell me more.\n", "**A**: Sure.\n", "an unprefixed line"],
                     mode="podcast")
    assert out == [
        Utterance("A", "Welcome to the show, today we talk about bees."),
        Utterance("A", "They dance."),
        Utterance("B", "Really?"),
        Utterance("B", "Tell me more."),
        Utterance("A", "Sure."),
        Utterance("A", "an unprefixed line"),
    ]


def test_blank_lines_are_skipped():
    assert [u.text for u in utterances(["\n\n**\nOne.\n\n"])] == ["One."]


def test_reading_chunks_start_short_and_keep_all_text():
    text = " ".join(f"Sentence number {i} is here." for i in range(40))
    chunks = [u.text for u in writer._chunks_for_reading(text)]
    assert len(chunks[0]) <= 120
    assert all(len(c) <= 280 for c in chunks)
    assert " ".join(chunks) == text


def test_target_words_stays_within_bounds():
    assert writer.target_words("word " * 10, "concise") == 40
    assert writer.target_words("word " * 100_000, "deep") == 2500
    assert writer.target_words("word " * 1000, "summary") == 350
    assert writer.target_words("word " * 1000, "bogus") == 350


def test_needs_claude():
    assert not writer.needs_claude("read", "es", "es")
    assert writer.needs_claude("read", "es", "en")  # translation
    assert writer.needs_claude("narrate", "es", "es")


def test_prompts():
    s = Settings(mode="podcast")
    assert "'A: '" in writer._system(s, "es", "en")
    assert "translate" in writer._system(Settings(mode="read"), "es", "en").lower()
    assert "words at most" in writer._user_prompt("hello", s)
    assert "words at most" not in writer._user_prompt("hello", Settings(mode="read"))
