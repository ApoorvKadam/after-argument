"""The review rule on made-up answers, and the shipped exchanges it runs on."""
from collections import Counter

from app import court


def ans(skeptical, clear=0.9, neither=0.0, opposing=0.0, side=True):
    """Made-up answers: clear is the Most + All share, split across the two."""
    a = {"delivery": {"noul": skeptical}, "impatient": {"noul": 0.2}, "open": {"noul": 0.6},
         "forceful": {"probabilities": {"0": 0.5, "1": 0.3, "2": 0.2}},
         "clarity": {"probabilities": {"almost_none": 0.0, "some": round(1 - clear, 4), "most": round(clear / 2, 4), "all": round(clear / 2, 4)}}}
    if side:
        a["position"] = {"probabilities": {"addressed": 1 - neither - opposing, "opposing": opposing, "neither": neither}}
    return a


def bench(gaps, extra=()):
    """Per justice: 3 exchanges to the petitioner's counsel at 0.5 + gap, 3 to the respondent's at 0.5."""
    rows = [(f"{j}{s[0]}{i}", j, s, ans(0.5 + g if s == "petitioner" else 0.5))
            for j, g in gaps.items() for s in ("petitioner", "respondent") for i in range(3)]
    return rows + list(extra)


def run(monkeypatch, rows):
    man = {c: {"clip": c, "docket": "T-1", "role": "eval", "justice": j, "side": s} for c, j, s, _ in rows}
    got = {c: a for c, _, _, a in rows}
    monkeypatch.setattr(court, "manifest", lambda: man)
    monkeypatch.setattr(court, "answers", lambda by, clip: got.get(clip))
    return court.evaluate("T-1", "hume")


def test_thresholds(monkeypatch):
    for g, category in [(0.15, "priority"), (0.10, "priority"), (0.075, "listen"), (0.05, "listen"), (0.025, "none"), (-0.3, "none")]:
        r = run(monkeypatch, bench({"A": g, "B": g}))
        assert r["category"] == category, (g, r["gap"])
    assert run(monkeypatch, bench({"A": 0.3}))["category"] == "insufficient"            # one justice is not enough


def test_gates(monkeypatch):
    unclear = [("Ax", "A", "petitioner", ans(0.9, clear=0.5))]                            # dropped: not clear enough
    procedural = [("Ay", "A", "petitioner", ans(0.9, neither=0.8))]                       # dropped: discusses neither side
    r = run(monkeypatch, bench({"A": 0.0, "B": 0.0}, unclear + procedural))
    assert r["justices"][0]["fund"] == 3 and r["valid"] == 12
    moved = [("Az", "A", "respondent", ans(0.9, opposing=0.8))]                           # to the respondent, about the petitioner
    r = run(monkeypatch, bench({"A": 0.0, "B": 0.0}, moved))
    assert r["justices"][0]["fund"] == 4 and r["justices"][0]["other"] == 3
    thin = [(c, j, s, ans(a["delivery"]["noul"], clear=0.5)) if c == "Ap0" else (c, j, s, a) for c, j, s, a in bench({"A": 0.3, "B": 0.3})]
    assert run(monkeypatch, thin)["category"] == "insufficient"                           # A falls to 2 clear exchanges


def test_clarity_check_is_most_plus_all_at_070_and_side_must_be_answered(monkeypatch):
    edge = [("Ax", "A", "petitioner", ans(0.9, clear=0.69)), ("Ay", "A", "petitioner", ans(0.9, clear=0.70)),
            ("Az", "A", "petitioner", ans(0.9, side=False))]                              # no side answer: dropped, never defaulted
    r = run(monkeypatch, bench({"A": 0.0, "B": 0.0}, edge))
    assert r["justices"][0]["fund"] == 4 and r["valid"] == 13
    assert court.clear({"clarity": {"probabilities": {"most": 0.35, "all": 0.35}}})
    assert not court.clear({"clarity": {"probabilities": {"both_clear": 0.99}}})          # a value outside the options counts for nothing


def test_signals_are_shown_not_used(monkeypatch):
    r = run(monkeypatch, bench({"A": 0.2, "B": 0.2}))
    assert r["signals"]["petitioner"] == {"impatient": 0.2, "open": 0.6, "forceful": 0.2}
    for q, high in [("impatient", {"noul": 0.9}), ("open", {"noul": 0.95}), ("forceful", {"probabilities": {"0": 0, "1": 0, "2": 1}})]:
        for side in ("petitioner", "respondent"):         # one signal, one side at a time: a side difference must not move the rank
            loud = [(c, j, s, {**a, q: high} if s == side else a) for c, j, s, a in bench({"A": 0.2, "B": 0.2})]
            r2 = run(monkeypatch, loud)
            assert (r2["gap"], r2["category"]) == (r["gap"], r["category"]) and r2["signals"][side][q] != r["signals"][side][q], (q, side)
    assert run(monkeypatch, bench({"A": 0.3}))["signals"] is None                         # no rank, nothing behind it


def test_gap_math(monkeypatch):
    r = run(monkeypatch, bench({"A": 0.10, "B": 0.04}))
    assert [j["gap"] for j in r["justices"]] == [0.1, 0.04] and r["gap"] == 0.07 and r["category"] == "listen"
    r = run(monkeypatch, bench({"A": 0.40, "B": -0.10, "C": 0.0}))
    assert r["gap"] == 0.1 and r["eligible"] == 3


def test_exactly_three_to_each_side(monkeypatch):
    r = run(monkeypatch, bench({"A": 0.3, "B": 0.3}))
    assert all(j["eligible"] and j["fund"] == 3 and j["other"] == 3 for j in r["justices"])
    two = [row for row in bench({"A": 0.3, "B": 0.3}) if row[0] != "Br2"]                  # B has only 2 to the respondent
    r = run(monkeypatch, two)
    assert [j["eligible"] for j in r["justices"]] == [True, False] and r["category"] == "insufficient"


def test_shipped_exchanges(saved_answers):
    ev = [c for c in court.manifest().values() if c["role"] == "eval"]
    assert len(ev) == 84
    per = Counter((c["docket"], c["justice"], c["side"]) for c in ev)
    assert set(per.values()) == {3}                                                        # 3 to each side per scored justice
    for c in ev:
        assert (court.DATA / "clips" / f"{c['clip']}.mp3").exists(), c["clip"]
        for by in ("words_only", "words_and_timing", "hume"):
            a = court.answers(by, c["clip"])
            assert a and set(a) >= set(court.QUESTIONS), (by, c["clip"])               # five heard answers and the side
    plan = [u for u in court.label_plan() if u["kind"] == "eval"]
    assert len(plan) == 36 and len({u["set"] for u in plan}) == 6 and len({u["position"] for u in plan}) == 3
