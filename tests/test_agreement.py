"""The Agreement report: label files read together, exclusions left out of every count, nothing while unset."""
import json
import os

from fastapi.testclient import TestClient

from app import agreement_court as agreement, court, main


def test_ties_at_the_cut_off_give_a_range():
    truth = {"b", "e"}
    assert agreement.budget({"a": .5, "b": .5, "c": .9, "d": .1, "e": .2}, truth, 2) == {"low": 0, "high": 1, "k": 2, "of": 5}
    assert agreement.budget({"a": .4, "b": .5, "c": .9, "d": .1, "e": .2}, truth, 2) == {"low": 1, "high": 1, "k": 2, "of": 5}
    assert agreement.budget({"a": None, "b": .5, "e": .5}, truth, 3) == {"low": 2, "high": 2, "k": 3, "of": 3}


def test_label_files_merge_exclusions_drop_and_unset_shows_nothing(tmp_path, monkeypatch, saved_answers):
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


def test_both_label_formats_top_third_and_chance(tmp_path, monkeypatch, saved_answers):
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
    assert r["found"] == {"of": 0, "hume": 0, "words_and_timing": 0}                   # none of the three is labeled skeptical
    assert (r["all"]["n"], r["all"]["k"], r["all"]["skeptical"], r["all"]["chance"]) == (3, 1, 0, 0.0)   # the whole-exchange "yes" answers are never scored
    monkeypatch.setattr(agreement, "skeptic", lambda by, c: None if (by == "pitch" and c == clips[3]) else 0.5)
    assert agreement.report()["all"]["methods"]["pitch"] is None                       # a missing score: not available, never ranked on fewer


def test_a_later_file_takes_the_five_answers_and_keeps_the_side(tmp_path, monkeypatch, saved_answers):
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


def test_a_disagreement_plays_the_justice_turn(tmp_path, monkeypatch, saved_answers):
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
    assert d["side"] == court.discussed(clip, court.answers("hume", clip))             # the side the rule uses, not only who was at the lectern


def test_the_side_discussed_follows_the_readers_answer(saved_answers):
    """An exchange counts toward the addressed counsel's side unless the reader says, with 0.70 or more, that it discusses the
    opposing side's position or neither; a clear exchange's counted side is the same side."""
    seen = set()
    for clip, c in court.manifest().items():
        ans = court.answers("hume", clip)
        if not ans or not ans.get("position"):
            continue
        other = "respondent" if c["side"] == "petitioner" else "petitioner"
        neither, opposing = (court.share(ans, "position", k) or 0 for k in ("neither", "opposing"))
        want = "neither" if neither >= court.GATE else other if opposing >= court.GATE else c["side"]
        assert court.discussed(clip, ans) == want
        assert court.valid_side(clip, ans) == (None if want == "neither" or not court.clear(ans) else want)
        seen.add("moved" if want == other else want if want == "neither" else "kept")
    assert "kept" in seen


def test_six_readers_are_compared_and_a_missing_one_says_not_run(tmp_path, monkeypatch, saved_answers):
    """Each of the six transcript readers has a column and a place in the budget ranking. A reader whose saved answers
    are absent shows as not run, never as a zero, and only the app's reader is asked the side."""
    clips = [c for c in court.manifest() if court.answers("hume", c)][:6]
    row = {"delivery": "no", "impatient": "no", "open": "yes", "forceful": "1", "clarity": "all", "position": "addressed", "cant_hear": ""}
    f = tmp_path / "labels.json"
    f.write_text(json.dumps({"clips": {c: row for c in clips}}))
    monkeypatch.setenv("AA_LABEL_FILES", str(f))
    stand_in = {c: court._load("words_and_timing")[c] for c in clips}      # one more reader's answers, borrowed from the app's reader
    real = court._load
    monkeypatch.setattr(court, "_load", lambda by: stand_in if by == "opus" else {} if by in ("sol", "terra", "luna", "haiku") else real(by))
    r = agreement.report()
    assert tuple(r["readers"]) == agreement.READERS and len(agreement.READERS) == 6 and agreement.READERS[0] == court.BASE
    assert r["per_question"]["delivery"]["opus"] == r["per_question"]["delivery"]["words_and_timing"]
    assert r["all"]["methods"]["opus"] == r["all"]["methods"]["words_and_timing"]
    assert r["per_question"]["position"]["opus"] is None and r["per_question"]["position"]["words_and_timing"][1] == 6
    assert r["per_question"]["delivery"]["haiku"] is None and r["all"]["methods"]["haiku"] is None and "haiku" not in r["methods_run"]
    assert r["readers_run"] == 2 and r["best_reader"] == r["per_question"]["delivery"]["words_and_timing"][0]
    page = TestClient(main.app).get("/agreement").text
    for name in court.READERS.values():
        assert name in page
    assert "not run" in page and "not asked" in page
    assert "differs from my label" in page or not r["disagreements"]


def test_the_chance_check_counts_every_way_to_deal_a_justices_exchanges(saved_answers):
    """Each scored justice's six shares can go to the two sides in 20 ways; the counts follow the rule's own rounding and the
    10-point line is never reached more often than the 5-point line. A case with no gap has no count."""
    for docket in court.hearings():
        ev, got = court.evaluate(docket, "hume"), court.rearranged(docket)
        if ev["gap"] is None:
            assert got is None
            continue
        if got is None:
            continue                                                         # too many ways to count on a page
        assert got["ways"] == 20 ** ev["eligible"] and 0 <= got["priority"] <= got["listen"] <= got["ways"]
        assert got["listen"] >= 1 if ev["gap"] >= court.LISTEN else True      # the real arrangement is one of them


def test_the_queue_says_what_the_views_change_and_what_was_tested(tmp_path, monkeypatch, saved_answers):
    clips = [c for c in court.manifest() if court.answers("hume", c)][:6]
    row = {"delivery": "no", "impatient": "no", "open": "yes", "forceful": "1", "clarity": "all", "position": "addressed", "cant_hear": ""}
    f = tmp_path / "labels.json"
    f.write_text(json.dumps({"clips": {c: row | ({"delivery": "yes"} if i < 2 else {}) for i, c in enumerate(clips)}}))
    monkeypatch.setenv("AA_LABEL_FILES", str(f))
    r = agreement.report()
    assert sum(x["n"] for x in r["by_case"]) == 6 and sum(x["skeptical"] for x in r["by_case"]) == 2
    assert sum(x["hume"][0] for x in r["by_case"]) == r["found"]["hume"] and sum(x["hume"][1] for x in r["by_case"]) == r["false_flags"]["hume"]
    page = TestClient(main.app).get("/").text
    assert "of the 2 labeled skeptical" in page and "has not been tested" in page and "arrangements for" in page
    monkeypatch.delenv("AA_LABEL_FILES")
    assert "labeled skeptical" not in TestClient(main.app).get("/").text      # no labels, no result on the first page


def test_labels_without_saved_answers_show_not_run_never_a_zero(tmp_path, monkeypatch):
    """Labels on a copy whose saved answers are absent: the case table says not run, and the first page states no result."""
    clips = list(court.manifest())[:6]
    row = {"delivery": "no", "impatient": "no", "open": "yes", "forceful": "1", "clarity": "all", "position": "addressed", "cant_hear": ""}
    f = tmp_path / "labels.json"
    f.write_text(json.dumps({"clips": {c: row | ({"delivery": "yes"} if i < 2 else {}) for i, c in enumerate(clips)}}))
    monkeypatch.setenv("AA_LABEL_FILES", str(f))
    monkeypatch.setattr(court, "has_answers", lambda by: False)
    r = agreement.report()
    assert r["by_case"] and all(x["hume"] is None and x["words_and_timing"] is None for x in r["by_case"])
    table = TestClient(main.app).get("/agreement").text.split("Skepticism, case by case")[1].split("</table>")[0]
    assert table.count("not run") == 4 * len(r["by_case"]) and " of 2<" not in table and " of 0<" not in table
    assert "labeled skeptical" not in TestClient(main.app).get("/").text
