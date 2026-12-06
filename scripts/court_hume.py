"""Hume on the justice's turn of each exchange (cut by scripts/court_turns.py), with the five listening questions: free
estimate, then the request through app.meter (cached; the 850,000-token batch cap is checked against the ledger before each
send). Answers go to data/court/answers/hume.json.
Usage: python scripts/court_hume.py <role: dev|eval|all> [clip ids file]"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, "/srv")
from app import court, hume, meter       # noqa: E402

role = sys.argv[1]
only = set(json.load(open(sys.argv[2]))) if len(sys.argv) > 2 else None
clips = [c for c in court.manifest().values() if (role == "all" or c["role"] == role) and (only is None or c["clip"] in only)]
path = court.DATA / "answers" / "hume.json"
done = json.loads(path.read_text()) if path.exists() else {}
todo = clips      # the meter answers an unchanged question set and clip from its cache, so only changed requests are sent
est = {c["clip"]: hume.estimate(court.turn(c["clip"])["seconds"], court.LISTENING) for c in todo}
print("exchanges", len(todo), "estimated tokens if none were cached", sum(est.values()), "ledger before", meter.spent("hume"), flush=True)


def one(c):
    try:
        r = meter.hume(court.TURNS / f"{c['clip']}.wav", court.LISTENING, est[c["clip"]], cap=meter.HUME_BATCH)
        return c["clip"], r, None
    except meter.CapReached as e:
        return c["clip"], None, str(e)
    except Exception as e:      # logged, not retried: a failed request may still have been billed
        return c["clip"], None, f"{type(e).__name__}: {e}"


errors = []
with ThreadPoolExecutor(4) as ex:
    for clip, r, err in ex.map(one, todo):
        if r:
            done[clip] = {**r["answers"], "_run_id": r.get("run_id"), "_input_tokens": r.get("input_tokens")}
        else:
            errors.append((clip, err))
if errors:      # write nothing: a failed request must neither keep an older answer nor drop a stored one (no key, expired key)
    sys.exit(f"not written: {len(errors)} requests failed, for example {errors[:3]}")
path.parent.mkdir(parents=True, exist_ok=True)
path.write_text(json.dumps(done, indent=0))
print("answered", len(todo) - len(errors), "errors", len(errors), errors[:5], "ledger after", meter.spent("hume"), flush=True)
