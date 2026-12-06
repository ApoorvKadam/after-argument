"""Upload and ask takes any file: a 7-minute M4A is converted, split at pauses and answered part by part (Hume stubbed)."""
import json
import re
import subprocess
import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from hume_audio_decisions.core.api_error import ApiError
from hume_audio_decisions.errors import BadRequestError, ServiceUnavailableError
from hume_audio_decisions.types.error import Error

from app import court, hume, main, meter

FUTURE = datetime(2999, 1, 1, tzinfo=ZoneInfo("America/New_York"))   # live listening on, whatever today's date
PAST = datetime(2000, 1, 1, tzinfo=ZoneInfo("America/New_York"))     # the evaluation key has expired


def test_any_file_split_and_answered(tmp_path, monkeypatch, saved_answers):
    m4a = tmp_path / "long.m4a"     # a tone with a 1-second pause every 20 seconds
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "aevalsrc=0.3*sin(440*2*PI*t)*gt(mod(t\\,20)\\,1):s=16000",
                    "-t", "420", "-c:a", "aac", str(m4a)], check=True)
    stored = next(iter(court._load("hume").values()))
    answers = {k: v for k, v in stored.items() if not k.startswith("_")}
    sent = []
    monkeypatch.setattr(meter, "DIR", tmp_path / "cache")
    monkeypatch.setattr(meter, "hume", lambda clip, spec, est: sent.append(hume.duration(clip)) or
                        {"run_id": "test-run", "answers": answers, "input_tokens": int(est), "latency_ms": 5})
    monkeypatch.setattr(hume, "estimate", lambda s, spec: int(s * 90) + 600)
    monkeypatch.setattr(hume, "available", lambda: True)
    monkeypatch.setattr(main, "EXPIRES", FUTURE)
    c = TestClient(main.app)
    page = c.post("/ask", files={"audio": ("long.m4a", m4a.read_bytes(), "audio/mp4")}).text
    assert "split into 2 parts, at pauses where possible" in page, page[-2000:]
    assert re.search(r"Part 2, \d+:\d\d to 7:00", page)          # absolute times, the last part ends at 7:00
    assert len(sent) == 2 and all(1 <= s <= 300 for s in sent) and abs(sum(sent) - 420) < 1
    again = c.post("/ask", files={"audio": ("long.m4a", m4a.read_bytes(), "audio/mp4")}).text
    assert len(sent) == 2 and '<span class="chip">saved answer</span>' in again and "Part 2" in again   # the same long file again: saved, nothing sent
    junk = c.post("/ask", files={"audio": ("notes.txt", b"not audio at all " * 50, "text/plain")}).text
    assert "not an audio or video recording" in junk


def test_after_the_key_expires(tmp_path, monkeypatch, saved_answers):
    """After expiry: no call to Hume, saved answers still come back, a new file gets the expiry sentence."""
    def no_call(*a, **k):
        raise AssertionError("no Hume call after the key expires")
    monkeypatch.setattr(main, "EXPIRES", PAST)
    monkeypatch.setattr(hume, "available", lambda: True)
    monkeypatch.setattr(meter, "hume", no_call)
    c = TestClient(main.app)
    assert "Live listening has ended" in c.get("/ask").text
    samples = main._samples()
    assert len(samples) == 3
    for s in samples:                                       # each sample turn returns its saved answer, all five questions shown
        saved = c.post("/ask", files={"audio": ("sample.wav", (court.DATA / "samples" / f"{s['clip']}.wav").read_bytes(), "audio/wav")}).text
        assert "saved answer from the evaluation" in saved and saved.count('class="dist"') == 5, s["clip"]
    tone = tmp_path / "tone.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=4", str(tone)], check=True)
    new = c.post("/ask", files={"audio": ("tone.wav", tone.read_bytes(), "audio/wav")}).text
    assert "Live listening ended when the evaluation key expired" in new and "Live listening has ended" in new
    monkeypatch.setattr(main, "EXPIRES", FUTURE)           # before expiry on a copy without a key: off, not "expired"
    monkeypatch.setattr(hume, "available", lambda: False)
    off = c.post("/ask", files={"audio": ("tone.wav", tone.read_bytes(), "audio/wav")}).text
    assert "Live listening is off on this copy" in off and "expired" not in off.split("form-error")[1][:300]


def _live(monkeypatch, estimate=1000):
    monkeypatch.setattr(hume, "estimate", lambda s, spec: estimate)
    monkeypatch.setattr(hume, "available", lambda: True)
    monkeypatch.setattr(main, "EXPIRES", FUTURE)
    monkeypatch.setattr(main, "_day", {})
    monkeypatch.setattr(main, "_uploads", defaultdict(deque))


def _tone(tmp_path, seconds=6):
    tone = tmp_path / "tone.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=300:duration={seconds}", str(tone)], check=True)
    return tone


def _answers():
    stored = next(iter(court._load("hume").values()))
    return {k: v for k, v in stored.items() if not k.startswith("_")}


def _sdk_error(cls, code, headers=None):
    """An error as the SDK raises it, with its typed body."""
    return cls(body=Error(type="error", code=code, message="test", request_id="req-test"), headers=headers)


def test_budget_comes_back_only_when_hume_refused_before_listening(tmp_path, monkeypatch):
    """A refusal before listening is not billed: the day's tokens and the hour's slot come back. Any other failure may have been
    billed, so both stay counted."""
    tone = _tone(tmp_path)
    for error, kept in ((_sdk_error(BadRequestError, "audio_decode_failed"), 0), (RuntimeError("connection lost"), 1000)):
        def fail(*a, **k):
            raise error
        monkeypatch.setattr(meter, "hume", fail)
        _live(monkeypatch)
        TestClient(main.app).post("/ask", files={"audio": ("tone.wav", tone.read_bytes(), "audio/wav")})
        assert sum(main._day.values()) == kept and sum(map(len, main._uploads.values())) == (1 if kept else 0), error


def test_day_count_settles_to_the_billed_tokens(tmp_path, monkeypatch, saved_answers):
    tone = _tone(tmp_path)
    monkeypatch.setattr(meter, "hume", lambda clip, spec, est: {"run_id": "r", "answers": _answers(), "input_tokens": 600})
    _live(monkeypatch)
    TestClient(main.app).post("/ask", files={"audio": ("tone.wav", tone.read_bytes(), "audio/wav")})
    assert sum(main._day.values()) == 600


def test_too_large_is_refused_before_the_form_is_read(tmp_path, monkeypatch):
    ran = []
    monkeypatch.setattr(hume, "prepare", lambda *a: ran.append(1))
    monkeypatch.setattr(main, "MAX_UPLOAD", 1000)
    r = TestClient(main.app).post("/ask", files={"audio": ("big.wav", b"0" * 200_000, "audio/wav")})
    assert r.status_code == 413 and "That file is over 24 MB." in r.text and not ran


def test_a_silence_check_that_times_out_is_a_plain_error(tmp_path, monkeypatch):
    tone = _tone(tmp_path)
    _live(monkeypatch)

    def slow(path):
        raise subprocess.TimeoutExpired("ffmpeg", 120)
    monkeypatch.setattr(hume, "silent", slow)
    r = TestClient(main.app).post("/ask", files={"audio": ("tone.wav", tone.read_bytes(), "audio/wav")})
    assert r.status_code == 200 and "failed or took too long" in r.text


def test_a_silent_part_of_a_long_file_is_not_sent(tmp_path, monkeypatch, saved_answers):
    m4a = tmp_path / "long.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "aevalsrc=0.3*sin(440*2*PI*t)*gt(mod(t\\,20)\\,1):s=16000",
                    "-t", "420", "-c:a", "aac", str(m4a)], check=True)
    answers = _answers()
    sent = []
    monkeypatch.setattr(meter, "DIR", tmp_path / "cache")
    monkeypatch.setattr(meter, "hume", lambda clip, spec, est: sent.append(clip) or {"run_id": "r", "answers": answers, "input_tokens": est})
    monkeypatch.setattr(hume, "silent", lambda path: str(path).endswith("part0.wav"))
    _live(monkeypatch)
    page = TestClient(main.app).post("/ask", files={"audio": ("long.m4a", m4a.read_bytes(), "audio/mp4")}).text
    assert len(sent) == 1 and sent[0].endswith("part1.wav") and "Silent, so it was not sent." in page
    assert sum(main._day.values()) == 1000


def test_limits_come_before_any_conversion(monkeypatch):
    """An address over the hourly limit, or an upload still waiting when its turn does not come, is refused before ffmpeg runs on the file."""
    ran = []

    def convert(*a):
        ran.append(1)
        raise RuntimeError("converted")
    monkeypatch.setattr(hume, "prepare", convert)
    monkeypatch.setattr(main, "_reviewer", lambda request: "t")
    monkeypatch.setattr(main, "_uploads", defaultdict(deque, {"t": deque([time.time()] * main.PER_HOUR)}))
    page = TestClient(main.app).post("/ask", files={"audio": ("x.wav", b"RIFF" + b"0" * 4000, "audio/wav")}).text
    assert f"sent {main.PER_HOUR} live uploads in the last hour" in page and not ran
    monkeypatch.setattr(main, "_uploads", defaultdict(deque))
    monkeypatch.setattr(main, "QUEUE_WAIT", 0.2)
    main._converting.acquire()                         # another upload is converting, and does not finish in time
    try:
        page = TestClient(main.app).post("/ask", files={"audio": ("x.wav", b"RIFF" + b"1" * 4000, "audio/wav")}).text
    finally:
        main._converting.release()
    assert "One upload at a time" in page and not ran


def test_a_second_upload_waits_its_turn(monkeypatch):
    """An upload that arrives while another is converting waits for it and is then processed, not refused."""
    ran = []

    def convert(*a):
        ran.append(1)
        raise RuntimeError("converted")
    monkeypatch.setattr(hume, "prepare", convert)
    monkeypatch.setattr(main, "_reviewer", lambda request: "w")
    monkeypatch.setattr(main, "_uploads", defaultdict(deque))
    monkeypatch.setattr(main, "QUEUE_WAIT", 5)
    main._converting.acquire()                         # another upload is converting, and finishes shortly
    threading.Timer(0.3, main._converting.release).start()
    page = TestClient(main.app).post("/ask", files={"audio": ("x.wav", b"RIFF" + b"2" * 4000, "audio/wav")}).text
    assert ran and "One upload at a time" not in page and main._line["n"] == 0


def test_a_full_waiting_line_refuses_at_once(monkeypatch):
    """Only a few uploads may wait at once: one more is asked to try again without waiting, so waiting cannot use up the workers."""
    monkeypatch.setattr(main, "_reviewer", lambda request: "f")
    monkeypatch.setattr(main, "_uploads", defaultdict(deque))
    monkeypatch.setattr(main, "_line", {"n": main.QUEUE_MAX})
    main._converting.acquire()                         # another upload is converting for longer than the test
    try:
        started = time.time()
        page = TestClient(main.app).post("/ask", files={"audio": ("x.wav", b"RIFF" + b"3" * 4000, "audio/wav")}).text
    finally:
        main._converting.release()
    assert "One upload at a time" in page and time.time() - started < main.QUEUE_WAIT / 2 and main._line["n"] == main.QUEUE_MAX


def test_typed_hume_errors_read_plainly():
    """The SDK raises typed errors: the code decides the line, a request the app built wrong is not blamed on the file, and
    a busy reply gives Hume's own wait."""
    assert hume.plain_error(_sdk_error(BadRequestError, "audio_too_short")) == "The recording is shorter than one second."
    assert hume.plain_error(_sdk_error(BadRequestError, "question_invalid")) == hume.APP_FAULT
    assert hume.plain_error(ApiError(status_code=404, body=None)) == hume.APP_FAULT
    assert "try again in 120 seconds" in hume.plain_error(_sdk_error(ServiceUnavailableError, "service_unavailable", {"Retry-After": "120"}))
    assert "try again later" in hume.plain_error(_sdk_error(ServiceUnavailableError, "service_unavailable"))


def test_the_paid_call_retries_twice(tmp_path, monkeypatch):
    seen = {}

    class Client:
        def __init__(self, **kw):
            seen.update(kw)
            raise RuntimeError("stop before sending")
    monkeypatch.setattr(hume, "DecisionsClient", Client)
    try:
        hume.ask(_tone(tmp_path), {"questions": {}})
    except RuntimeError:
        pass
    assert seen == {"max_retries": 2}


def test_an_answer_that_is_missing_reads_unavailable(tmp_path, monkeypatch, saved_answers):
    answers = _answers()
    answers.pop("clarity")
    answers["forceful"] = {"probabilities": {"0": 0.5}}          # levels missing: not shown as 0 percent
    monkeypatch.setattr(meter, "hume", lambda clip, spec, est: {"run_id": "r", "answers": answers, "input_tokens": 600})
    _live(monkeypatch)
    page = TestClient(main.app).post("/ask", files={"audio": ("tone.wav", _tone(tmp_path).read_bytes(), "audio/wav")}).text
    assert page.count("Answer unavailable.") == 2 and page.count('class="dist"') == 5


def test_a_long_file_with_a_failed_part_is_not_saved_whole(tmp_path, monkeypatch, saved_answers):
    """Only a long file whose every part was answered is saved whole; after a failed part the same file is sent again."""
    m4a = tmp_path / "long.m4a"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "aevalsrc=0.3*sin(440*2*PI*t)*gt(mod(t\\,20)\\,1):s=16000",
                    "-t", "420", "-c:a", "aac", str(m4a)], check=True)
    answers, sent = _answers(), []

    def busy_second(clip, spec, est):
        sent.append(clip)
        if len(sent) == 2:
            raise _sdk_error(ServiceUnavailableError, "service_unavailable")
        return {"run_id": "r", "answers": answers, "input_tokens": est}
    monkeypatch.setattr(meter, "DIR", tmp_path / "cache")
    monkeypatch.setattr(meter, "hume", busy_second)
    _live(monkeypatch)
    whole = meter.key("hume-audio-decisions", court.LISTENING, digest=meter.file_sha(m4a))
    c = TestClient(main.app)
    assert "Hume is busy" in c.post("/ask", files={"audio": ("long.m4a", m4a.read_bytes(), "audio/mp4")}).text
    assert meter.cached("upload", whole) is None
    page = c.post("/ask", files={"audio": ("long.m4a", m4a.read_bytes(), "audio/mp4")}).text
    assert len(sent) == 4 and "Part 2" in page and meter.cached("upload", whole)


def test_only_the_samples_are_called_the_evaluation(tmp_path, monkeypatch, saved_answers):
    """A reviewer's own file answered before comes back as a saved answer, not as one from the evaluation."""
    tone = _tone(tmp_path)
    monkeypatch.setattr(meter, "DIR", tmp_path / "cache")
    meter._store("hume", meter.key("hume-audio-decisions", court.LISTENING, digest=meter.file_sha(tone)),
                 {"run_id": "r", "answers": _answers(), "input_tokens": 600})
    page = TestClient(main.app).post("/ask", files={"audio": ("tone.wav", tone.read_bytes(), "audio/wav")}).text
    assert '<span class="chip">saved answer</span>' in page and "saved answer from the evaluation" not in page


def test_each_wrong_code_logs_where_the_address_came_from(monkeypatch, capsys):
    """One line per wrong code, naming the source of the address and never the address or the code."""
    monkeypatch.setattr(main, "ACCESS", "open-sesame")
    monkeypatch.setattr(main, "_failed", {})
    c = TestClient(main.app)
    c.post("/enter", data={"code": "guess-one"}, headers={"cf-connecting-ip": "192.0.2.7"})
    c.post("/enter", data={"code": "guess-two"})
    c.post("/enter", data={"code": "open-sesame"}, headers={"cf-connecting-ip": "192.0.2.7"})
    log = [x for x in capsys.readouterr().out.splitlines() if x.startswith("access:")]
    assert log == ["access: wrong code; address from the Cloudflare header", "access: wrong code; address from the connection"]
    assert not any(s in "".join(log) for s in ("192.0.2.7", "guess", "open-sesame"))
