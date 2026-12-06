"""After Argument's data and its one rule. Files on disk are the database: data/court/ holds the hearings, the cut exchanges,
each method's answers and the label plan; my labels live outside the repository (AA_LABELS_DIR)."""
import json
import os
import wave
from datetime import datetime
from collections import Counter
from functools import cache
from itertools import combinations, product
from math import fsum, prod
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "court"
LABELS = Path(os.environ.get("AA_LABELS_DIR") or DATA / "labels")
SAVED = Path(os.environ.get("AA_SAVED_DIR") or "/etc/secrets")   # saved model answers, kept out of the public repository
SIDE = json.loads((ROOT / "config" / "side_question.json").read_text())             # the side question's wording and its context
LISTENING = json.loads((ROOT / "config" / "listening_questions.json").read_text())   # the five listening questions Hume is asked on the justice's turn
QUESTIONS = {**LISTENING["questions"], "position": SIDE["questions"]["position"]}     # the rule's six: five heard, the side read
SIGNALS = ("impatient", "open", "forceful")    # shown behind each rank; the rule does not use them
TURNS = DATA / "turns"       # each exchange's justice turn, cut by scripts/court_turns.py (local only)
GATE = 0.70                  # clarity and side checks: 70 percent of listeners
PRIORITY, LISTEN = 0.10, 0.05   # reopen the review at 10 points, listen before deciding at 5
MIN_PER_SIDE, MIN_JUSTICES = 3, 2
FUND_SIDE = "petitioner"     # fixed rule: the fund always backs the petitioner
METHODS = {"hume": "Hume, listening to the voice", "words_and_timing": "Transcript reader, words and timing", "words_only": "Transcript reader, words only", "pitch": "Measured voice pitch"}
BASE = "words_and_timing"               # Hume shares this reader's side answer and rule; only the five listening answers differ
READERS = {"words_and_timing": "Sonnet 5.5", "opus": "Opus 5.5", "sol": "GPT-6.2 Sol", "terra": "GPT-6.1 Terra", "luna": "GPT-6 Luna", "haiku": "Haiku 5.5"}   # the six transcript readers
# of the evaluation, each given the whole exchange's words and timing; the first is the app's reader, the other five answered the labeled exchanges only
SET_CHOICES = {"petitioner": "More doubtful toward the petitioner's side", "respondent": "More doubtful toward the respondent's side",
               "same": "About the same", "cannot_judge": "Cannot judge"}


def _json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


@cache
def hearings():
    return _json(DATA / "hearings.json", {})


@cache
def manifest():
    return {c["clip"]: c for c in _json(DATA / "manifest.json", [])}


@cache
def label_plan():
    return _json(DATA / "label_plan.json", [])


@cache
def turn_times():
    """Each exchange's justice turn, first word to last, in seconds of the hearing's recording (the unit Hume hears)."""
    return _json(DATA / "turn_times.json", {})


FILES = {"hume": "hume", "words_and_timing": "sonnet_words_and_timing", "words_only": "sonnet_words_only", "side": "sonnet_words_and_timing_side",
         **{r: f"{r}_words_and_timing" for r in READERS if r != "words_and_timing"}}   # Hume on the justice's turn; the
# transcript reader (Sonnet 5.5) on the whole exchange's words and timing, and its side answer from a prompt of its own


@cache
def _load(by):
    name = f"{FILES.get(by, by)}.json"
    path = DATA / "answers" / name
    return _json(path if path.exists() else SAVED / name, {})


def answers(by, clip):
    """One method's answers for one exchange: {question: {probabilities}}. The five heard questions come from Hume's file for
    Hume and from each reader's own file for the readers; the side comes from the reader's side answer for all."""
    five = _load(by).get(clip)
    if not five:
        return None
    side = _load("side").get(clip)
    return {**five, "position": side["position"]} if side else dict(five)


def has_answers(by):
    return bool(_load(by) and _load("side"))


def share(ans, q, option):
    return ((ans or {}).get(q) or {}).get("probabilities", {}).get(option)


def label_questions():
    """The questions on the labeling pages, in order: AA_LABEL_QUESTIONS names some of the rule's six; unset, all six."""
    names = [q for q in os.environ.get("AA_LABEL_QUESTIONS", "").split(",") if q]
    return {q: QUESTIONS[q] for q in names} if names else QUESTIONS


def turn(clip):
    """The justice's turn Hume hears for this exchange, when it has been cut: its address and length."""
    p = TURNS / f"{clip}.wav"
    if not p.exists():
        return None
    with wave.open(str(p)) as w:
        return {"src": f"/turns/{clip}.wav", "seconds": round(w.getnframes() / w.getframerate(), 2), "path": p}


def options(q, s=None):
    """The answer values a question takes: yes/no for noul, level indexes for score, option names for choice."""
    s = s or QUESTIONS[q]
    return ["yes", "no"] if s["type"] == "noul" else [str(i) for i in range(len(s["criteria"]))] if s["type"] == "score" \
        else [c["name"] for c in s["criteria"]]


def option_labels(q, s=None):
    """What a person reads for each answer value."""
    s = s or QUESTIONS[q]
    if s["type"] == "noul":
        return {"yes": "Yes", "no": "No"}
    if s["type"] == "score":
        return {str(i): name for i, name in enumerate(s["criteria"])}
    return {c["name"]: c["description"].split(":")[0] for c in s["criteria"]}


def option_hints(q, s=None):
    s = s or QUESTIONS[q]
    if s["type"] == "noul":
        return [f"Yes: {s['criteria']['true']}", f"No: {s['criteria']['false']}"]
    if s["type"] == "score":
        return [f"From {s['criteria'][0].lower()} to {s['criteria'][-1].lower()}."]
    return [c["description"] + "." for c in s["criteria"]]


def skeptical(ans):
    """The estimated share of listeners who hear the justice as skeptical (question 1)."""
    d = (ans or {}).get("delivery") or {}
    return d.get("noul") if "noul" in d else d.get("probabilities", {}).get("skeptical")


def top(ans, q):
    """A method's answer as one value, comparable with a person's: yes when the noul share is 0.5 or more, else the likeliest level or option."""
    a = (ans or {}).get(q) or {}
    if "noul" in a:
        return "yes" if a["noul"] >= 0.5 else "no"
    p = a.get("probabilities") or {}
    return max(p, key=p.get) if p else None


def clear(ans):
    """The clarity check: listeners who would understand most or all of the justice's speech, 0.70 or more."""
    return round((share(ans, "clarity", "most") or 0) + (share(ans, "clarity", "all") or 0), 4) >= GATE


def heard(ans, q):
    """One signal as a share of listeners: answering yes (impatient, open), or "Forcefully" (forceful)."""
    a = (ans or {}).get(q) or {}
    return a.get("noul") if "noul" in a else (a.get("probabilities") or {}).get("2")


def valid_side(clip, ans):
    """The side whose position the exchange discusses, or None when it is missing evidence: not clear enough, or no side answer.
    Side: the addressed counsel's side (the part of the argument the exchange falls in), moved to the other side when the reader
    says "the opposing side's position" with 0.70+, dropped when it says "neither side's position" with 0.70+."""
    side = discussed(clip, ans) if clear(ans) else None
    return None if side == "neither" else side


def discussed(clip, ans):
    """The side an exchange is read as discussing, whether or not it is clear enough to count: "neither" when the reader says
    neither side's position with 0.70+, None when the side was not answered."""
    c = manifest()[clip]
    if not (ans or {}).get("position"):
        return None
    if (share(ans, "position", "neither") or 0) >= GATE:
        return "neither"
    other = "respondent" if c["side"] == "petitioner" else "petitioner"
    return other if (share(ans, "position", "opposing") or 0) >= GATE else c["side"]


def evaluate(docket, by, clips=None):
    """The rule for one hearing and one method: per justice D = mean skeptical share toward the fund's side minus toward the
    other side (3+ valid exchanges each), averaged over eligible justices (2 or more). Never a reversal probability."""
    pool = [c for c in manifest().values() if c["docket"] == docket and c["role"] == "eval" and (clips is None or c["clip"] in clips)]
    per_justice = {}
    for c in pool:
        if by == "pitch":
            ans_b = answers("words_and_timing", c["clip"])
            side = valid_side(c["clip"], ans_b) if ans_b else None
            s = (_load("pitch").get(c["clip"]) or {}).get("z")
        else:
            ans = answers(by, c["clip"])
            side = valid_side(c["clip"], ans) if ans else None
            s = skeptical(ans)
        if side is None or s is None:
            continue
        per_justice.setdefault(c["justice"], {"petitioner": [], "respondent": []})[side].append((s, c["clip"]))
    justices = []
    for j, sides in sorted(per_justice.items()):
        fund = sides[FUND_SIDE]
        other = sides["respondent" if FUND_SIDE == "petitioner" else "petitioner"]
        ok = len(fund) >= MIN_PER_SIDE and len(other) >= MIN_PER_SIDE
        d = round(mean(s for s, _ in fund) - mean(s for s, _ in other), 3) if fund and other else None
        justices.append({"justice": j, "fund": len(fund), "other": len(other), "eligible": ok, "gap": d,
                         "top": max(fund, default=(None, None))[1], "exchanges": {"petitioner": sorted(sides["petitioner"], key=lambda x: x[1]),
                                                                                 "respondent": sorted(sides["respondent"], key=lambda x: x[1])}})
    elig = [x for x in justices if x["eligible"]]
    gap = round(mean(x["gap"] for x in elig), 3) if len(elig) >= MIN_JUSTICES else None
    signals = None
    if gap is not None and by != "pitch":      # over the same exchanges that made the gap, per side; shown, never used
        signals = {}
        for side in ("petitioner", "respondent"):
            got = [answers(by, k) for x in elig for _, k in x["exchanges"][side]]
            signals[side] = {q: round(mean(v), 3) if (v := [s for a in got if (s := heard(a, q)) is not None]) else None for q in SIGNALS}
    if by == "pitch":
        category = "pitch ranking" if gap is not None else "insufficient"
    elif gap is None:
        category = "insufficient"
    else:
        category = "priority" if gap >= PRIORITY else "listen" if gap >= LISTEN else "none"
    return {"docket": docket, "by": by, "gap": gap, "category": category, "justices": justices, "eligible": len(elig),
            "valid": sum(x["fund"] + x["other"] for x in justices), "pool": len(pool), "signals": signals}


ORDER = ["priority", "listen", "none", "pitch ranking", "insufficient"]


def queue(by, status="pending"):
    rows = [evaluate(d, by) | {"hearing": h} for d, h in hearings().items() if h["status"] == status]
    return sorted(rows, key=lambda r: (ORDER.index(r["category"]), -(r["hearing"].get("exposure") or 0), -(r["gap"] if r["gap"] is not None else -9)))


@cache
def rearranged(docket):
    """How often each line is reached when the side is made not to matter: every way to deal each scored justice's own Hume
    shares to the two sides, with the gap worked out exactly as the rule does. None when the case has no gap."""
    ev = evaluate(docket, "hume")
    if ev["gap"] is None:
        return None
    other = "respondent" if FUND_SIDE == "petitioner" else "petitioner"
    per = []
    for x in ev["justices"]:
        if x["eligible"]:
            vals = [s for side in (FUND_SIDE, other) for s, _ in x["exchanges"][side]]
            k, idx = len(x["exchanges"][FUND_SIDE]), range(len(vals))
            per.append(Counter(round(mean(vals[i] for i in pick) - mean(vals[i] for i in idx if i not in pick), 3) for pick in combinations(idx, k)))
    ways = prod(sum(c.values()) for c in per)
    if ways > 2_000_000:
        return None
    n = len(per)
    avg = (lambda v: fsum(v) / n) if n in (1, 2, 4, 8) else mean      # dividing by a power of two is exact, so this is the rule's own mean
    out = {"ways": ways, "listen": 0, "priority": 0}
    for combo in product(*(c.items() for c in per)):
        g, count = round(avg([v for v, _ in combo]), 3), prod(c for _, c in combo)
        out["listen"] += count * (g >= LISTEN)
        out["priority"] += count * (g >= PRIORITY)
    return out


# my labels -------------------------------------------------------------------------------------------------------------------------
def _labels_path():
    return LABELS / "court_labels.json"


def labels():
    return _json(_labels_path(), {"clips": {}, "sets": {}, "positions": {}, "finished": None})


def _write_labels(value, event):
    LABELS.mkdir(parents=True, exist_ok=True)
    tmp = _labels_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=1))
    os.replace(tmp, _labels_path())
    with (LABELS / "court_labels_log.jsonl").open("a") as fh:
        fh.write(json.dumps({"at": now(), **event}) + "\n")


def now():
    return datetime.now(ZoneInfo("America/New_York")).isoformat(timespec="seconds")


def save_clip_label(clip, row):
    cur = labels()
    cur["clips"][clip] = {**row, "labeled_at": now()}
    _write_labels(cur, {"kind": "clip", "clip": clip, **row})


def save_decision(kind, unit, choice, note=""):
    cur = labels()
    cur[kind][unit] = {"choice": choice, "note": note, "labeled_at": now()}
    _write_labels(cur, {"kind": kind, "unit": unit, "choice": choice, "note": note})


def finished():
    return bool(labels().get("finished"))


def finish():
    cur = labels()
    cur["finished"] = now()
    _write_labels(cur, {"kind": "finish"})


def changed_by_listening(docket):
    """True when Hume's review action differs from words and timing's: the one place the accent colour is used."""
    a, c = evaluate(docket, BASE)["category"], evaluate(docket, "hume")["category"]
    return a != c and "insufficient" not in (a, c)


def coverage_gap(docket):
    """When exactly one of words and timing and Hume reached an action (the other has too few exchanges): how many of
    the reader's exchanges the checks dropped, and how many of those by the clarity check, an audio question a transcript
    reader cannot really answer. Shown in grey, never with the accent. None otherwise."""
    a, c = evaluate(docket, BASE)["category"], evaluate(docket, "hume")["category"]
    if a == c or "insufficient" not in (a, c):
        return None
    clips = [x["clip"] for x in manifest().values() if x["docket"] == docket and x["role"] == "eval"]
    ans = {k: answers(BASE, k) for k in clips}
    dropped = [k for k in clips if not ans[k] or valid_side(k, ans[k]) is None]
    return {"reader": a, "dropped": len(dropped), "of": len(clips), "by_clarity": sum(1 for k in dropped if ans[k] and not clear(ans[k]))}


@cache
def hero():
    """The example heard first: among the evaluation exchanges of the decided hearings, the one where Hume's skeptical share
    sits furthest above the words-and-timing reader's (same words, different voice). Chosen by that fixed rule."""
    best, gap = None, -9
    for c in manifest().values():
        if c["role"] != "eval" or hearings()[c["docket"]]["status"] != "decided":
            continue
        h, b = skeptical(answers("hume", c["clip"])), skeptical(answers("words_and_timing", c["clip"]))
        if h is not None and b is not None and h - b > gap:
            best, gap = c, h - b
    return best
