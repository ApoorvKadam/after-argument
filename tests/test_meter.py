"""The money paths, with no billed call: a request past a cap is refused before it is sent, and a cached request reuses its
saved answer."""
import json

import pytest

from app import court, hume, meter


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(meter, "DIR", tmp_path)
    monkeypatch.setattr(meter, "LEDGER", tmp_path / "ledger.jsonl")
    return tmp_path / "ledger.jsonl"


def clip():
    return next(p for p in (court.DATA / "clips").glob("*.mp3"))


def test_hume_refused_past_the_token_cap(ledger, monkeypatch):
    ledger.write_text(json.dumps({"kind": "hume", "tokens": 900}) + "\n")
    monkeypatch.setattr(hume, "ask", lambda *a, **k: pytest.fail("sent past the cap"))
    with pytest.raises(meter.CapReached):
        meter.hume(clip(), {"questions": {}}, estimate_tokens=200, cap=1000)
    assert ledger.read_text().count("\n") == 1                       # nothing reserved for a refused call


def test_language_model_refused_past_the_dollar_cap(ledger, monkeypatch):
    import anthropic
    ledger.write_text(json.dumps({"kind": "claude-opus-5-5", "tokens": 1, "usd": 10.0}) + "\n")
    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **k: pytest.fail("sent past the cap"))
    with pytest.raises(meter.CapReached):
        meter.llm("claude-opus-5-5", "system", "words of one exchange", {"type": "object"})


def test_a_file_that_fails_to_convert_reserves_nothing(ledger, monkeypatch):
    def broken(*a, **k):
        raise RuntimeError("ffmpeg failed")
    monkeypatch.setattr(hume, "to_wav", broken)
    monkeypatch.setattr(hume, "ask", lambda *a, **k: pytest.fail("sent a file that never converted"))
    with pytest.raises(RuntimeError):
        meter.hume(clip(), {"questions": {}}, estimate_tokens=200)
    assert not ledger.exists() or ledger.read_text() == ""


def test_language_model_refused_when_the_next_call_could_pass_the_cap(ledger, monkeypatch):
    import anthropic
    ledger.write_text(json.dumps({"kind": "claude-opus-5-5", "tokens": 1, "usd": 9.99}) + "\n")
    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **k: pytest.fail("sent past the cap"))
    with pytest.raises(meter.CapReached):
        meter.llm("claude-opus-5-5", "system", "words of one exchange", {"type": "object"}, max_tokens=4000)


def test_a_cached_request_reuses_its_saved_answer(ledger, monkeypatch):
    sent = []
    monkeypatch.setattr(hume, "ask", lambda wav, req: sent.append(wav) or {"run_id": "r1", "answers": {"q": {}}, "input_tokens": 120})
    first = meter.hume(clip(), {"questions": {"q": 1}}, estimate_tokens=100)
    again = meter.hume(clip(), {"questions": {"q": 1}}, estimate_tokens=100)
    assert len(sent) == 1 and first == again
    rows = [json.loads(x) for x in ledger.read_text().splitlines()]
    assert [r["state"] for r in rows] == ["reserved", "settled"] and meter.spent("hume")[0] == 120
    meter.hume(clip(), {"questions": {"q": 2}}, estimate_tokens=100)    # a different question set is a new request
    assert len(sent) == 2


def test_a_request_refused_before_listening_gives_its_reservation_back(ledger, monkeypatch):
    class Refused(Exception):
        def __init__(self, code):
            self.status_code = code
    for code, kept in ((400, 0), (429, 0), (503, 200)):      # a 4xx was never listened to; a 5xx may have been billed
        ledger.write_text("")
        monkeypatch.setattr(hume, "ask", lambda *a, c=code, **k: (_ for _ in ()).throw(Refused(c)))
        with pytest.raises(Refused):
            meter.hume(clip(), {"questions": {}, "n": code}, estimate_tokens=200)
        assert meter.spent("hume")[0] == kept, code


def test_a_key_from_the_file_in_pieces_matches_the_saved_samples(saved_answers):
    from app import court
    for wav in sorted((court.DATA / "samples").glob("*.wav")):
        k = meter.key("hume-audio-decisions", court.LISTENING, digest=meter.file_sha(wav))
        assert k == meter.key("hume-audio-decisions", court.LISTENING, wav.read_bytes()) and meter.cached("hume", k), wav.name


def test_a_saved_answer_is_found_under_a_name_the_host_accepts(tmp_path, monkeypatch):
    """Some hosts refuse a secret file whose name starts with a digit, so a saved answer may carry a leading "saved_"."""
    monkeypatch.setattr(meter, "SAVED", tmp_path)
    monkeypatch.setattr(meter, "DIR", tmp_path / "cache")
    (tmp_path / "saved_0abc.json").write_text('{"a": 1}')
    (tmp_path / "1def.json").write_text('{"b": 2}')
    assert meter.cached("hume", "0abc") == {"a": 1} and meter.cached("hume", "1def") == {"b": 2}
    assert meter.cached("hume", "2ghi") is None and meter.cached("upload", "0abc") is None
