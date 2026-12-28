import json

import pytest

from bench import match
from bench.players import ProviderError, Reply, Spec
from bench.render import label


def test_parse_reply():
    assert match.parse('Sure!\n```json\n{"option": 2, "then": "STOP", "comment": "a  b"}\n```', 2) == (1, "stop", "a b")
    for bad in ("no json", '{"option": 3, "then": "roll"}', '{"option": true, "then": "roll"}', '{"option": 1, "then": "x"}'):
        with pytest.raises(ValueError):
            match.parse(bad, 2)


def test_bad_replies_are_logged_then_forced(tmp_path, monkeypatch):
    monkeypatch.setattr(match, "ask", lambda *a: Reply("nonsense", 1.0, {"output": 5}, "m"))
    end = match.play([Spec("claude", "x"), Spec("baseline", "rule28")], 1, tmp_path, echo=lambda *_: None)
    events = [json.loads(x) for x in (tmp_path / "match.jsonl").read_text().splitlines()]
    mine = [e for e in events if e["type"] == "decision" and e["player"] == 0]
    assert end["winner"] is not None
    assert all(e["forced"] and len(e["rejected"]) == 3 and e["usage"]["output"] == 15 for e in mine)


def test_outage_stops_the_match_and_resume_matches_uninterrupted_play(tmp_path, monkeypatch):
    calls = 0

    def answer(*_):
        nonlocal calls
        calls += 1
        if calls == 6:
            raise ProviderError("rate limit")
        return Reply('{"option": 1, "then": "roll"}' if calls % 3 else '{"option": 1, "then": "stop"}', 1.0)

    monkeypatch.setattr(match, "ask", answer)
    specs = [Spec("claude", "x"), Spec("baseline", "rule28")]
    with pytest.raises(ProviderError):
        match.play(specs, 3, tmp_path / "a", echo=lambda *_: None)
    before = (tmp_path / "a/match.jsonl").read_text().splitlines()[1:]
    match.play(specs, 3, tmp_path / "a", echo=lambda *_: None)
    after = (tmp_path / "a/match.jsonl").read_text().splitlines()[1:]
    assert after[: len(before)] == before and json.loads(after[-1])["type"] == "end"


def test_labels():
    assert label("claude:claude-haiku-5-5") == "Claude Haiku 5.5"
    assert label("codex:gpt-6.3-astra@low") == "GPT-6.3 Astra (low)"
