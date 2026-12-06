"""The labeling pages: the justice's turn, the question set chosen for each copy, and finishing only when every entry is saved."""
from fastapi.testclient import TestClient

from app import court, main
from scripts.court_turns import filters


def test_short_turns_are_centred_in_silence():
    assert filters(3.0).endswith(",adelay=1000:all=1,apad=whole_dur=5.0")
    assert "adelay" not in filters(8.0) and "apad" not in filters(8.0)


def test_each_copy_asks_its_own_questions(monkeypatch):
    monkeypatch.delenv("AA_LABEL_QUESTIONS", raising=False)
    assert list(court.label_questions()) == list(court.QUESTIONS)
    monkeypatch.setenv("AA_LABEL_QUESTIONS", "delivery,impatient,open,forceful,clarity,position")
    qs = court.label_questions()
    assert list(qs) == ["delivery", "impatient", "open", "forceful", "clarity", "position"]
    assert court.options("clarity", qs["clarity"]) == ["almost_none", "some", "most", "all"]      # the justice-only wording
    assert court.options("forceful", qs["forceful"]) == ["0", "1", "2"]


def test_saving_and_finishing_count_every_entry(monkeypatch, tmp_path):
    clips = [c for c, v in court.manifest().items() if v["role"] == "eval"][:2]
    monkeypatch.setattr(main, "LABELING", True)
    monkeypatch.setattr(court, "LABELS", tmp_path)
    monkeypatch.setattr(court, "label_plan", lambda: [{"n": i + 1, "clip": c, "kind": "again"} for i, c in enumerate(clips)])
    monkeypatch.setenv("AA_LABEL_QUESTIONS", "impatient,open,forceful")
    monkeypatch.setattr(court, "finish", lambda: (_ for _ in ()).throw(AssertionError("finished with entries unsaved")))
    c = TestClient(main.app, base_url="http://localhost:8065")
    site = {"origin": "http://localhost:8065"}
    assert c.post("/label/finish", data={"stop": ""}, headers=site, follow_redirects=False).headers["location"] == "/label/done"
    assert c.post("/label/1", data={"impatient": "yes", "open": "no"}, headers=site).status_code == 400   # every question answered
    r = c.post("/label/1", data={"impatient": "yes", "open": "no", "forceful": "2"}, headers=site, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/label/2"
    saved = court.labels()["clips"][clips[0]]
    assert (saved["impatient"], saved["open"], saved["forceful"]) == ("yes", "no", "2") and "delivery" not in saved
