"""My labels against each method, exchange by exchange: per question, each method beside always giving the most common label,
and at a review budget of the top third, how many flagged exchanges the labels mark skeptical. The five listening questions and
the budget count only exchanges labeled with all five on the justice's turn; a label that holds only the side counts for the side.
Numerators and denominators always."""
import json
import os
from collections import Counter
from pathlib import Path

from app import court

METHODS = ("hume", "words_and_timing", "words_only", "pitch")
COLUMNS = ("hume", "words_and_timing", "words_only")   # per question: Hume's answers (its five), the reader's with timing and from the words alone; the side is the timing reader's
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
    disagreements = []
    for c in five:
        said = top(court.answers("hume", c), "delivery")
        if valid("delivery", lab[c]) and said and said != lab[c]["delivery"]:
            t = court.turn_times().get(c)       # the play button plays the justice's turn, what Hume and the labels judged
            disagreements.append({"clip": c, "label": lab[c]["delivery"], "said": said,
                                  "share": court.skeptical(court.answers("hume", c)), "c": m[c],
                                  "turn": [round(t[0] - m[c]["start"], 2), round(t[1] - m[c]["start"], 2)] if t else None})
    return {"clips": len(clips), "excluded_cant_hear": len(clips) - len(heard), "five": len(five), "side_only": len(heard) - len(five),
            "all": ranking(lab, five),
            "per_question": per_q, "baseline": base, "false_flags": false_flags, "disagreements": disagreements[:40],
            "methods_run": [a for a in METHODS if court.has_answers(a)]}
