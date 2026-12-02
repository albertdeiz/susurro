"""The writer against a fake `claude -p` and a fake Anthropic SDK."""

import json
import sys
import threading
import types

import pytest

from susurro import writer
from susurro.config import Settings
from susurro.writer import Utterance, WriterError

# Stands in for `claude -p --input-format stream-json --output-format stream-json`: reads one
# user message, logs it and its argv, then replays the events in $FAKE_CLAUDE_EVENTS.
FAKE_CLI = r'''
import json, os, sys
message = sys.stdin.readline()
with open(os.environ["FAKE_CLAUDE_LOG"], "a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "message": json.loads(message)}) + "\n")
spec = json.load(open(os.environ["FAKE_CLAUDE_EVENTS"]))
for ev in spec["events"]:
    print(json.dumps(ev) if isinstance(ev, dict) else ev, flush=True)
sys.stderr.write(spec.get("stderr", ""))
sys.exit(spec.get("code", 0))
'''


def delta(text):
    return {"type": "stream_event", "event": {
        "type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}}


@pytest.fixture
def cli(tmp_path, monkeypatch):
    exe = tmp_path / "claude"
    exe.write_text(f"#!{sys.executable}\n{FAKE_CLI}")
    exe.chmod(0o755)
    log, events = tmp_path / "log.jsonl", tmp_path / "events.json"
    monkeypatch.setenv("FAKE_CLAUDE_LOG", str(log))
    monkeypatch.setenv("FAKE_CLAUDE_EVENTS", str(events))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(writer, "_claude_cli", lambda: str(exe))

    def run(evs, s=Settings(mode="narrate"), text="Some text.", stderr="", code=0):
        events.write_text(json.dumps({"events": evs, "stderr": stderr, "code": code}))
        try:
            return list(writer.write(text, s, "en", "en", threading.Event()))
        finally:
            writer.shutdown()

    run.calls = lambda: [json.loads(line) for line in log.read_text().splitlines()]
    return run


def test_cli_streams_lines(cli):
    out = cli([{"type": "system"}, "not json", delta("First line of the "),
               delta("narration here.\nSecond line."), {"type": "result", "result": "x"}])
    assert out == [Utterance("A", "First line of the narration here."),
                   Utterance("A", "Second line.")]
    call = cli.calls()[0]
    assert call["argv"][call["argv"].index("--model") + 1] == Settings.model
    assert "<text>\nSome text.\n</text>" in call["message"]["message"]["content"]
    assert "--system-prompt" in call["argv"]


def test_cli_uses_the_result_when_no_deltas_arrive(cli):
    assert cli([{"type": "result", "result": "Only the result."}]) == \
        [Utterance("A", "Only the result.")]


def test_cli_error_result(cli):
    with pytest.raises(WriterError, match="claude -p failed: overloaded"):
        cli([{"type": "result", "is_error": True, "result": "overloaded"}])


def test_cli_exit_without_text(cli):
    with pytest.raises(WriterError, match="exited with code 3: not logged in"):
        cli([], stderr="not logged in", code=3)


def test_no_backend(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(writer, "_claude_cli", lambda: None)
    assert writer.backend_name() == "none"
    with pytest.raises(WriterError, match="No ANTHROPIC_API_KEY"):
        list(writer.write("Text.", Settings(mode="narrate"), "en", "en", threading.Event()))


def test_read_mode_needs_no_backend(monkeypatch):
    monkeypatch.setattr(writer, "_claude_cli", lambda: None)
    out = list(writer.write("Hello there. Bye.", Settings(), "en", "en", threading.Event()))
    assert out == [Utterance("A", "Hello there. Bye.")]


# ---------------------------------------------------------------- API backend


class FakeStream:
    def __init__(self, chunks, stop_reason):
        self.text_stream = iter(chunks)
        self._stop = stop_reason

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return types.SimpleNamespace(stop_reason=self._stop)


@pytest.fixture
def api(monkeypatch):
    import anthropic

    calls = []

    def run(chunks=(), stop_reason="end_turn", raises=None, s=Settings(mode="podcast")):
        def stream(**kwargs):
            calls.append(kwargs)
            if raises:
                raise raises
            return FakeStream(chunks, stop_reason)

        client = types.SimpleNamespace(
            beta=types.SimpleNamespace(messages=types.SimpleNamespace(stream=stream)))
        monkeypatch.setattr(anthropic, "Anthropic", lambda: client)
        return list(writer.write("Some text.", s, "es", "en", threading.Event()))

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    run.calls = calls
    return run


def test_api_streams_lines(api):
    out = api(["A: Hello and welcome to ", "the show today.\nB: Hi!\n"])
    assert out == [Utterance("A", "Hello and welcome to the show today."), Utterance("B", "Hi!")]
    kwargs = api.calls[0]
    assert kwargs["model"] == Settings.model
    assert "natural English" in kwargs["system"]
    assert kwargs["messages"][0]["content"].startswith("<text>\nSome text.\n</text>")


def test_api_refusal(api):
    with pytest.raises(WriterError, match="declined"):
        api(["A: Partial."], stop_reason="refusal")


def test_api_errors_become_writer_errors(api):
    import anthropic

    # Stand-ins for the SDK's HTTP request and response: only these attributes are read.
    request = types.SimpleNamespace(method="POST", url="https://api.anthropic.com/v1/messages")
    with pytest.raises(WriterError, match="Can't reach"):
        api(raises=anthropic.APIConnectionError(request=request))
    response = types.SimpleNamespace(request=request, status_code=401, headers={})
    with pytest.raises(WriterError, match="not valid"):
        api(raises=anthropic.AuthenticationError("bad key", response=response, body=None))
