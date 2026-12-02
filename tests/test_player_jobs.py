"""The player end to end, with a fake script, fake synthesis and no sound."""

import threading
import time
from pathlib import Path

import pytest

from susurro import player, tts, writer
from susurro.config import Settings
from susurro.writer import Utterance


def wait_until(predicate, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.005)
    raise AssertionError("timed out")


class Fakes:
    def __init__(self, monkeypatch, tmp_path):
        self.script: list[Utterance] = []
        self.writes = 0
        self.synthesized: list[tuple[str, str, str, float]] = []  # (engine, text, voice, speed)
        self.played: list[str] = []
        self.hold = threading.Event()  # set: lines marked "HOLD" play until interrupted
        self.error: Exception | None = None
        self.chimes: list[str] = []
        self.tmp = tmp_path
        lock = threading.Lock()

        def write(text, s, source, lang, cancel):
            self.writes += 1
            if self.error:
                raise self.error
            yield from self.script

        def synthesize(engine, text, voice, speed, retries=1):
            with lock:
                self.synthesized.append((engine, text, voice, speed))
            path = self.tmp / f"{len(self.synthesized)}.mp3"
            path.touch()
            return tts.Audio(path)

        def play(p, job, audio, text, gen):
            self.played.append(text)
            p.status = "speaking"
            hold = text.startswith("HOLD")
            for _ in range(10_000 if hold else 3):
                if job.cancel.is_set() or job.gen != gen:
                    return
                if job.paused:
                    while job.paused and not job.cancel.is_set():
                        p.status = "paused"
                        time.sleep(0.002)
                    p.status = "speaking"
                time.sleep(0.002)

        monkeypatch.setattr(writer, "write", write)
        monkeypatch.setattr(tts, "synthesize", synthesize)
        monkeypatch.setattr(player.Player, "_play", play)
        monkeypatch.setattr(player, "chime", self.chimes.append)

    def lines(self, *texts):
        self.script = [Utterance(t.split(":", 1)[0], t.split(":", 1)[1].strip())
                       if t[:2] in ("A:", "B:") else Utterance("A", t) for t in texts]


@pytest.fixture
def fakes(monkeypatch, tmp_path):
    return Fakes(monkeypatch, tmp_path)


@pytest.fixture
def p():
    pl = player.Player()
    yield pl
    pl.stop()


def finished(p):
    return p.progress() is not None and p.progress().finished


def test_plays_every_line_in_order_and_keeps_the_job(fakes, p):
    fakes.lines("One.", "---", "Two.", "Three.")
    p.speak("Text to read.", Settings(mode="narrate"))
    wait_until(lambda: finished(p))
    assert fakes.played == ["One.", "Two.", "Three."]  # "---" isn't speakable
    prog = p.progress()
    assert [t for _, t in prog.lines] == ["One.", "Two.", "Three."]
    assert prog.written and prog.paused
    assert p.status == "idle" and not p.busy


def test_podcast_hosts_get_their_own_voices(fakes, p):
    s = Settings(mode="podcast", language="en")
    fakes.lines("A: Hi.", "B: Hello.")
    p.speak("Some text.", s)
    wait_until(lambda: finished(p))
    voices = {text: voice for _, text, voice, _ in fakes.synthesized}
    assert voices == {"Hi.": s.voice("en"), "Hello.": s.partner_voice("en")}
    assert voices["Hi."] != voices["Hello."]


def test_synthesis_runs_ahead_but_only_prefetch_lines(fakes, p):
    fakes.lines("HOLD first.", *[f"Line {i}." for i in range(10)])
    p.speak("Text.", Settings(mode="narrate"))
    wait_until(lambda: p.progress() and p.progress().written and fakes.played)
    time.sleep(0.05)
    assert len(fakes.synthesized) == player.PREFETCH + 1


def test_stop_drops_the_job(fakes, p):
    fakes.lines("HOLD first.", "Second.")
    p.speak("Text.", Settings(mode="narrate"))
    wait_until(lambda: fakes.played)
    p.stop()
    time.sleep(0.05)
    assert fakes.played == ["HOLD first."]
    assert p.progress() is None and p.status == "idle"


def test_pause_and_resume(fakes, p):
    fakes.lines("HOLD first.")
    p.speak("Text.", Settings(mode="narrate"))
    wait_until(lambda: fakes.played)
    p.toggle_pause()
    wait_until(lambda: p.status == "paused")
    assert p.progress().paused
    p.toggle_pause()
    wait_until(lambda: p.status == "speaking")


def test_seek_and_skip(fakes, p):
    fakes.lines("HOLD 0.", "Line 1.", "HOLD 2.", "Line 3.")
    p.speak("Text.", Settings(mode="narrate"))
    wait_until(lambda: p.progress() and p.progress().written and fakes.played)
    p.seek(2)
    wait_until(lambda: fakes.played[-1] == "HOLD 2.")
    p.skip(-1)  # line 2 has barely started: goes to line 1, which then plays on
    wait_until(lambda: fakes.played[-2:] == ["Line 1.", "HOLD 2."])
    p.skip(1)
    wait_until(lambda: finished(p))
    assert fakes.played == ["HOLD 0.", "HOLD 2.", "Line 1.", "HOLD 2.", "Line 3."]


def test_replay_reuses_the_script(fakes, p):
    fakes.lines("One.", "Two.")
    p.speak("Text.", Settings(mode="narrate"))
    wait_until(lambda: finished(p))
    p.toggle_pause()  # play on a finished job replays it
    wait_until(lambda: len(fakes.played) == 4 and finished(p))
    assert fakes.played == ["One.", "Two.", "One.", "Two."]
    assert fakes.writes == 1


def test_voice_change_resynthesizes_without_a_new_script(fakes, p):
    fakes.lines("HOLD 0.", "Line 1.")
    p.speak("Text.", Settings(mode="narrate"))
    wait_until(lambda: p.progress() and p.progress().written and fakes.played)
    p.update(Settings(mode="narrate", speed=1.5))
    wait_until(lambda: fakes.played.count("HOLD 0.") == 2)
    p.skip(1)
    wait_until(lambda: finished(p))
    assert fakes.writes == 1
    assert fakes.played == ["HOLD 0.", "HOLD 0.", "Line 1."]  # current line restarts
    assert {speed for *_, speed in fakes.synthesized[-2:]} == {1.5}


def test_mode_change_asks_for_a_new_script(fakes, p):
    fakes.lines("HOLD 0.")
    p.speak("Text.", Settings(mode="narrate"))
    wait_until(lambda: fakes.played)
    fakes.lines("New.")
    p.update(Settings(mode="podcast"))
    wait_until(lambda: finished(p))
    assert fakes.writes == 2
    assert fakes.played == ["HOLD 0.", "New."]


def test_writer_error_is_reported(fakes, p):
    fakes.error = writer.WriterError("Claude declined this text.")
    p.speak("Text.", Settings(mode="narrate"))
    wait_until(lambda: not p.busy)
    assert p.status == "error: Claude declined this text."
    assert p.progress() is None


def test_synthesis_error_skips_the_line(fakes, p, monkeypatch):
    real = tts.synthesize

    def flaky(engine, text, voice, speed, retries=1):
        if text == "Bad.":
            raise tts.TTSError("edge-tts: offline")
        return real(engine, text, voice, speed)

    monkeypatch.setattr(tts, "synthesize", flaky)
    fakes.lines("Bad.", "Good.")
    p.speak("Text.", Settings(mode="narrate"))
    wait_until(lambda: finished(p))
    # The error is reported (status and chime), and playback goes on with the next line.
    assert fakes.played == ["Good."]
    assert player.CHIME_ERROR in fakes.chimes


def test_new_speak_cancels_the_previous_job(fakes, p):
    fakes.lines("HOLD old.")
    p.speak("Old.", Settings(mode="narrate"))
    wait_until(lambda: fakes.played)
    fakes.lines("New.")
    p.speak("New text.", Settings(mode="narrate"))
    wait_until(lambda: finished(p))
    assert fakes.played == ["HOLD old.", "New."]
    assert p.last_text == "New text."
