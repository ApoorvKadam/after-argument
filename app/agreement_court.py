"""My labels against each method, exchange by exchange: per question, each method beside always giving the most common label,
and at a review budget of the top third, how many flagged exchanges the labels mark skeptical. The five listening questions and
the budget count only exchanges labeled with all five on the justice's turn; a label that holds only the side counts for the side.
Numerators and denominators always."""
import json
import os
from collections import Counter
from pathlib import Path

from app import court

READERS = tuple(court.READERS)         # the six transcript readers given the words and timing; the first is the app's reader
COLUMNS = ("hume", *READERS, "words_only")   # per question: Hume's answers (its five), each reader's with timing, and the app's reader from the words alone; the side is the app's reader's
METHODS = (*COLUMNS, "pitch")          # ranked at the listening budget: every column, and measured pitch
FIVE = tuple(court.LISTENING["questions"])


top = court.top


def skeptic(by, clip):
    if by == "pitch":
        return (court._load("pitch").get(clip) or {}).get("z")
    return court.skeptical(court.answers(by, clip))


def budget(scores, truth, k):
    """Flag the k highest scores and count flags the labels also mark skeptical. Scores tied at the cut-off make a
    range: the tied exchanges labeled skeptical taken last (low) and first (high)."""
    vals = {u: s for u, s in scores.items() if s is not None}
    if not vals or k <= 0:
        return {"low": 0, "high": 0, "k": k, "of": len(scores)}
    cut = sorted(vals.values(), reverse=True)[min(k, len(vals)) - 1]
    above = [u for u in vals if vals[u] > cut]
    tied = [u for u in vals if vals[u] == cut]
    need, base, t_true = k - len(above), sum(u in truth for u in above), sum(u in truth for u in tied)
    return {"low": base + min(t_true, max(0, need - (len(tied) - t_true))), "high": base + min(need, t_true), "k": k, "of": len(scores)}


def labels():
    """The labels, read together from every file AA_LABEL_FILES names (separated by os.pathsep). A later file wins
    answer by answer, so an exchange whose five justice-turn answers and side sit in different files gets both. Unset,
    the page shows no figures. A named file that is missing raises: a partial set must never pass for the whole one."""
    out = {}
    for p in filter(None, os.environ.get("AA_LABEL_FILES", "").split(os.pathsep)):
        for clip, row in json.loads(Path(p).read_text()).get("clips", {}).items():
            out[clip] = out.get(clip, {}) | row
    return out


def valid(q, row):
    """A label counts for a question only when it is one of that question's answers; any other value is ignored."""
    return row.get(q) in court.options(q)


def ranking(lab, clips):
    """Each method flags the top third of the exchanges by its skeptical share; chance is the top third times the share the
    labels mark skeptical."""
    rated = [c for c in clips if valid("delivery", lab[c])]
    truth = {c for c in rated if lab[c]["delivery"] == "yes"}
    k = round(len(rated) / 3)
    got = {}
    for by in METHODS:                    # a method missing a score on any rated exchange is shown as not available, not ranked on fewer
        scores = {c: skeptic(by, c) for c in rated}
        got[by] = budget(scores, truth, k) if all(s is not None for s in scores.values()) else None
    return {"n": len(rated), "k": k, "skeptical": len(truth), "chance": round(k * len(truth) / len(rated), 1) if rated else None,
            "methods": got, "ranged": any(b and b["low"] != b["high"] for b in got.values())}


def report(exclude=()):
    """Every count on the Agreement page; clips in exclude are left out before anything is counted."""
    lab, m = labels(), court.manifest()
    clips = sorted(c for c in lab if c in m and c not in exclude)
    heard = [c for c in clips if lab[c].get("cant_hear") != "yes"]       # "cannot hear the justice" marks are excluded
    five = [c for c in heard if all(valid(q, lab[c]) for q in FIVE)]
    per_q, base = {}, {}
    for q in court.QUESTIONS:
        rows = [c for c in (five if q in FIVE else heard) if valid(q, lab[c])]
        if not rows:
            continue
        per_q[q] = {}
        for col in COLUMNS:
            pairs = [(lab[c][q], top(court.answers(col, c), q)) for c in rows] if not (col != "words_and_timing" and q == "position") else []
            pairs = [(h, a) for h, a in pairs if a]
            per_q[q][col] = [sum(h == a for h, a in pairs), len(pairs)] if pairs else None      # only the words-and-timing reader is asked the side
        v, n = Counter(lab[c][q] for c in rows).most_common(1)[0]
        base[q] = {"answer": court.option_labels(q).get(v, v), "n": n, "of": len(rows)}
    nos = [c for c in five if valid("delivery", lab[c]) and lab[c]["delivery"] == "no"]
    false_flags = {"of": len(nos)} | {col: sum(top(court.answers(col, c), "delivery") == "yes" for c in nos) for col in ("hume", "words_and_timing")}
    yeses = [c for c in five if valid("delivery", lab[c]) and lab[c]["delivery"] == "yes"]
    found = {"of": len(yeses)} | {col: sum(top(court.answers(col, c), "delivery") == "yes" for c in yeses) for col in ("hume", "words_and_timing")}
    ran = {col: court.has_answers(col) for col in ("hume", "words_and_timing")}     # a system whose saved answers are absent was not run: no count, never a zero
    by_case = {}
    for c in five:
        if valid("delivery", lab[c]):
            h = court.hearings().get(m[c]["docket"], {})
            row = by_case.setdefault(m[c]["docket"], {"case": h.get("name", ""), "pending": h.get("status") == "pending", "n": 0, "skeptical": 0,
                                                      **{col: [0, 0] if ran[col] else None for col in ran}})     # per system: found, wrongly called
            yes = lab[c]["delivery"] == "yes"
            row["n"] += 1
            row["skeptical"] += yes
            for col in ran:
                if ran[col] and top(court.answers(col, c), "delivery") == "yes":
                    row[col][0 if yes else 1] += 1
    rest = [q for q in FIVE if q != "delivery" and q in per_q]
    none_beat = bool(rest) and all(c[0] <= base[q]["n"] for q in rest for c in per_q[q].values() if c)
    disagreements = []
    for c in five:
        said = top(court.answers("hume", c), "delivery")
        if valid("delivery", lab[c]) and said and said != lab[c]["delivery"]:
            t = court.turn_times().get(c)       # the play button plays the justice's turn, what Hume and the labels judged
            disagreements.append({"clip": c, "label": lab[c]["delivery"], "said": said,
                                  "share": court.skeptical(court.answers("hume", c)), "c": m[c],
                                  "side": court.discussed(c, court.answers("hume", c)),      # the side the rule counts it toward
                                  "case": court.hearings().get(m[c]["docket"], {}).get("name", ""),
                                  "turn": [round(t[0] - m[c]["start"], 2), round(t[1] - m[c]["start"], 2)] if t else None})
    return {"clips": len(clips), "excluded_cant_hear": len(clips) - len(heard), "five": len(five), "side_only": len(heard) - len(five),
            "all": ranking(lab, five),
            "per_question": per_q, "baseline": base, "false_flags": false_flags, "found": found, "by_case": sorted(by_case.values(), key=lambda r: (not r["pending"], r["case"])),
            "rest": len(rest), "none_beat_common": none_beat, "disagreements": disagreements[:40],
            "readers": {r: court.READERS[r] for r in READERS},
            "readers_run": sum(bool(per_q.get("delivery", {}).get(r)) for r in READERS),
            "best_reader": max((per_q["delivery"][r][0] for r in READERS if per_q.get("delivery", {}).get(r)), default=None),
            "methods_run": [a for a in METHODS if court.has_answers(a)]}
