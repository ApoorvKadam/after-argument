"""The Agreement report: label files read together, exclusions left out of every count, nothing while unset."""
import json
import os

from app import agreement_court as agreement, court


def test_ties_at_the_cut_off_give_a_range():
    truth = {"b", "e"}
    assert agreement.budget({"a": .5, "b": .5, "c": .9, "d": .1, "e": .2}, truth, 2) == {"low": 0, "high": 1, "k": 2, "of": 5}
    assert agreement.budget({"a": .4, "b": .5, "c": .9, "d": .1, "e": .2}, truth, 2) == {"low": 1, "high": 1, "k": 2, "of": 5}
    assert agreement.budget({"a": None, "b": .5, "e": .5}, truth, 3) == {"low": 2, "high": 2, "k": 3, "of": 3}


def test_label_files_merge_exclusions_drop_and_unset_shows_nothing(tmp_path, monkeypatch):
    clips = [c for c in court.manifest() if court.answers("hume", c)][:3]
    row = {q: court.options(q)[0] for q in court.QUESTIONS} | {"cant_hear": ""}
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps({"clips": {clips[0]: row, clips[1]: row}}))
    b.write_text(json.dumps({"clips": {clips[2]: row}}))
    monkeypatch.delenv("AA_LABEL_FILES", raising=False)
    assert agreement.report()["clips"] == 0
    monkeypatch.setenv("AA_LABEL_FILES", f"{a}{os.pathsep}{b}")
    assert agreement.report()["clips"] == 3
    left = agreement.report(exclude=[clips[2]])
    assert left["clips"] == 2 and left["all"]["methods"]["hume"]["of"] == 2


def test_both_label_formats_top_third_and_chance(tmp_path, monkeypatch):
    """Labels without the five justice-turn answers count for the side only; the five-question labels count for every question and the budget. The top
    third of 3 is 1; chance is the top third times the skeptical share."""
    clips = [c for c in court.manifest() if court.answers("hume", c)][:6]
    old = {"delivery": "yes", "emphasis": "3", "position": "addressed", "answered": "direct", "concede": "no", "clarity": "both_clear", "cant_hear": ""}
    new = {"delivery": "no", "impatient": "no", "open": "yes", "forceful": "1", "clarity": "all", "position": "addressed", "cant_hear": ""}
    f = tmp_path / "labels.json"
    f.write_text(json.dumps({"clips": {c: (old if i < 3 else new) for i, c in enumerate(clips)}}))
    monkeypatch.setenv("AA_LABEL_FILES", str(f))
    r = agreement.report()
    assert (r["clips"], r["five"]) == (6, 3)
    assert {q: r["baseline"][q]["of"] for q in r["baseline"]} == {"delivery": 3, "impatient": 3, "open": 3, "forceful": 3, "clarity": 3, "position": 6}
    assert r["per_question"]["position"]["hume"] is None and r["per_question"]["position"]["words_only"] is None and r["per_question"]["position"]["words_and_timing"][1] == 6
    assert r["false_flags"] == {"of": 3} | {col: sum(court.top(court.answers(col, c), "delivery") == "yes" for c in clips[3:]) for col in ("hume", "words_and_timing")}
    assert (r["all"]["n"], r["all"]["k"], r["all"]["skeptical"], r["all"]["chance"]) == (3, 1, 0, 0.0)   # the whole-exchange "yes" answers are never scored
    monkeypatch.setattr(agreement, "skeptic", lambda by, c: None if (by == "pitch" and c == clips[3]) else 0.5)
    assert agreement.report()["all"]["methods"]["pitch"] is None                       # a missing score: not available, never ranked on fewer


def test_a_later_file_takes_the_five_answers_and_keeps_the_side(tmp_path, monkeypatch):
    clip = next(c for c in court.manifest() if court.answers("hume", c))
    old = {"delivery": "yes", "position": "neither", "clarity": "both_clear", "cant_hear": ""}
    new = {"delivery": "no", "impatient": "no", "open": "yes", "forceful": "1", "clarity": "all", "cant_hear": ""}
    a, b = tmp_path / "old.json", tmp_path / "new.json"
    a.write_text(json.dumps({"clips": {clip: old}}))
    b.write_text(json.dumps({"clips": {clip: new}}))
    monkeypatch.setenv("AA_LABEL_FILES", f"{a}{os.pathsep}{b}")
    assert agreement.labels()[clip] == new | {"position": "neither"}
    monkeypatch.setenv("AA_LABEL_FILES", str(a))
    r = agreement.report()
    assert (r["clips"], r["five"], r["all"]["n"]) == (1, 0, 0) and "delivery" not in r["per_question"]   # a whole-exchange answer alone is not scored


def test_a_disagreement_plays_the_justice_turn(tmp_path, monkeypatch):
    """Hume and the labels judged the justice's turn alone, so its play button starts and ends there."""
    m = court.manifest()
    clip = next(c for c in sorted(court.turn_times()) if c in m and court.top(court.answers("hume", c), "delivery") == "no")
    row = {q: court.options(q)[0] for q in court.QUESTIONS} | {"delivery": "yes", "cant_hear": ""}
    f = tmp_path / "labels.json"
    f.write_text(json.dumps({"clips": {clip: row}}))
    monkeypatch.setenv("AA_LABEL_FILES", str(f))
    d = agreement.report()["disagreements"][0]
    start, end = court.turn_times()[clip]
    assert d["clip"] == clip and d["turn"] == [round(start - m[clip]["start"], 2), round(end - m[clip]["start"], 2)]
