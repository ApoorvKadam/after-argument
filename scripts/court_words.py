"""The transcript readers: a language model answers questions about an exchange from its words alone, or with their
timing, as estimated shares of listeners. Names are replaced with roles. Every call goes through app.meter (cached, capped).
AA_READER_SET picks the questions: "listen" (the default), the five listening questions Hume is asked (the context without
its line about the audio); "position", the side question alone, as frozen, in a prompt of its own.
Usage: [AA_READER_SET=listen|position] python scripts/court_words.py <model> <words_only|words_and_timing> <role: dev|eval|all> [clip ids file] [out name]"""
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, "/srv")
from app import court, meter       # noqa: E402

POSITION = os.environ.get("AA_READER_SET") == "position"
if POSITION:
    QS, CONTEXT = {"position": court.QUESTIONS["position"]}, court.SIDE["context"]
else:
    QS, CONTEXT = court.LISTENING["questions"], court.LISTENING["context"].replace(" The clip holds only the justice's voice.", "")


def system(by):
    return ("You estimate how a panel of human listeners would answer questions about an exchange from a United States Supreme Court "
            "oral argument, but you only have the words" + (" and their timing" if by == "words_and_timing" else "") + ". " + CONTEXT +
            " For each question, give the share of listeners (0 to 1) who would choose each answer: for a yes/no question the share answering yes; for the others the shares across options or levels, summing to 1.")


def _props(q, s):
    if s["type"] == "noul":
        return {"type": "object", "additionalProperties": False, "required": ["yes"], "properties": {"yes": {"type": "number"}}}
    keys = court.options(q, s)
    return {"type": "object", "additionalProperties": False, "required": keys, "properties": {k: {"type": "number"} for k in keys}}


def _line(q, s):
    if s["type"] == "noul":
        return f"- {q}: {s['instructions']} Give the share who would answer yes. yes = {s['criteria']['true']} no = {s['criteria']['false']}"
    if s["type"] == "score":
        return f"- {q}: {s['instructions']} Levels: " + "; ".join(f"{i} = {name}" for i, name in enumerate(s["criteria"]))
    return f"- {q}: {s['instructions']} Options: " + "; ".join(f"{c['name']} = {c['description']}" for c in s["criteria"])


SCHEMA = {"type": "object", "additionalProperties": False, "required": list(QS), "properties": {q: _props(q, s) for q, s in QS.items()}}
QTEXT = "\n".join(_line(q, s) for q, s in QS.items())


def user(c, by):
    t = c["timing"]
    timing = (f"\nTIMING: the justice speaks for {t['justice_s']} s; counsel starts {t['pause_s']} s after the justice stops"
              f"{' (negative: counsel starts while the justice is still talking)' if t['pause_s'] < 0 else ''}; counsel speaks for "
              f"{t['counsel_s_in_clip']} s within the excerpt; the justice's turn {'ends' if t['justice_cut_off'] else 'does not end'} "
              f"in an interruption; counsel's turn {'is' if t['counsel_cut_off'] else 'is not'} cut off.") if by == "words_and_timing" else ""
    return (f"JUSTICE: {c['justice_text']}\nCOUNSEL (the addressed counsel): {c['counsel_text']}{timing}\n\nQuestions:\n{QTEXT}\n"
            "Reply with JSON only.")


def norm(ans):
    """The reader's shares in the same shape as Hume's answers: noul as one share, score and choice as probabilities."""
    out = {}
    for q, s in QS.items():
        a = ans.get(q, {})
        if s["type"] == "noul":
            out[q] = {"type": "noul", "noul": round(min(1.0, max(0.0, float(a.get("yes", 0)))), 4)}
            continue
        p = {k: max(0.0, float(a.get(k, 0))) for k in court.options(q, s)}
        tot = sum(p.values())
        if not tot:
            raise ValueError(f"{q}: the reply gives every option zero")     # the reply stays cached, so a rerun costs nothing
        p = {k: round(v / tot, 4) for k, v in p.items()}
        out[q] = {"type": s["type"], "probabilities": p}
        if s["type"] == "score":
            out[q]["score"] = round(sum(int(k) * v for k, v in p.items()), 4)
    return out


if __name__ == "__main__":
    model, by, role = sys.argv[1], sys.argv[2], sys.argv[3]
    only = set(json.load(open(sys.argv[4]))) if len(sys.argv) > 4 and sys.argv[4] != "-" else None
    out_name = sys.argv[5] if len(sys.argv) > 5 else f"{model.replace('/', '-')}_{by}" + ("_side" if POSITION else "")
    clips = [c for c in court.manifest().values() if (role == "all" or c["role"] == role) and (only is None or c["clip"] in only)]
    path = court.DATA / "answers" / f"{out_name}.json"
    done = json.loads(path.read_text()) if path.exists() else {}

    def one(c):
        r = meter.llm(model, system(by), user(c, by), SCHEMA)
        return c["clip"], {**norm(r["answer"]), "_model": model}

    with ThreadPoolExecutor(4) as ex:
        for clip, ans in ex.map(one, clips):
            done[clip] = ans
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(done, indent=0))
    print(out_name, model, "answered", len(clips), "| spent", meter.spent(model))
