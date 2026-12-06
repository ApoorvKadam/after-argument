"""Every billed call, from the meter's ledger and the cached answers, into data/court/results/costs.json: per call, per run
and per clip. A call logged without a purpose gets one from its kind."""
import json
import statistics as st
import sys

sys.path.insert(0, "/srv")
from app import meter      # noqa: E402

def _runs():
    """run_id -> clip role, from the stored answers."""
    from app import court
    p = court.DATA / "answers" / "hume.json"
    return {a.get("_run_id"): "evaluation" if court.manifest().get(clip, {}).get("role") == "eval" else "development"
            for clip, a in (json.loads(p.read_text()) if p.exists() else {}).items()}


RUN_OF = None


def purpose(row):
    """What a paid call was for: the run name logged with it, else its kind (and for Hume, the clips' role)."""
    global RUN_OF
    if row.get("purpose"):
        return row["purpose"]
    kind = row["kind"]
    if kind == "hume":
        RUN_OF = RUN_OF or _runs()
        run = row.get("run_id") or (meter.cached("hume", row.get("key")) or {}).get("run_id")
        return RUN_OF.get(run, "development") + " clips"
    if kind.startswith("gpt-audio"):
        return "audio model"
    if kind == "claude-haiku-5-5":
        return "checks and set selection"
    return "transcript readers"


rows = [json.loads(x) for x in meter.LEDGER.open()]
calls = [r for r in rows if r["kind"] != "hume" or r.get("state") == "settled"]     # a reservation or a released refusal was not billed
for r in calls:
    if r["kind"] == "hume":     # a settled ledger row holds billed minus reserved tokens; the billed count is in the saved answer
        r["tokens"] = (meter.cached("hume", r["key"]) or {}).get("input_tokens") or 0
    r["purpose"] = purpose(r)
    r["service"] = "Hume Audio Decision API" if r["kind"] == "hume" else "OpenAI" if r["kind"].startswith("gpt") else "Anthropic"
hume = [json.loads(p.read_text()) for p in (meter.DIR / "hume").glob("*.json")]
tok = [h["input_tokens"] for h in hume if h.get("input_tokens")]
lat = sorted(h["latency_ms"] for h in hume if h.get("latency_ms"))
llm = [json.loads(p.read_text()) for p in (meter.DIR / "llm").glob("*.json")]
by = {}
for r in calls:
    k = (r["service"], r["kind"] if r["kind"] != "hume" else "hume", r["purpose"])
    b = by.setdefault(k, {"calls": 0, "tokens": 0, "usd": 0.0})
    b["calls"] += r["kind"] != "hume" or r.get("state") == "settled"
    b["tokens"] += r.get("tokens") or 0
    b["usd"] += r.get("usd") or 0.0
hume_tokens = sum(tok)
out = {
    "note": "Every billed call. Hume tokens are billed input tokens from each response (received.input_tokens).",
    "per_run": [{"service": s, "model": m, "purpose": p, **{k: round(v, 6) if isinstance(v, float) else v for k, v in b.items()}}
                for (s, m, p), b in sorted(by.items())],
    "hume": {"requests": len(tok), "input_tokens": hume_tokens, "usd": round(hume_tokens * meter.HUME_PRICE, 4),
             "tokens_per_request_mean": round(st.mean(tok)) if tok else None,
             "usd_per_request_mean": round(st.mean(tok) * meter.HUME_PRICE, 5) if tok else None,
             "latency_ms_median": lat[len(lat) // 2] if lat else None, "latency_ms_p95": lat[int(len(lat) * 0.95)] if lat else None,
             "lifetime_cap_tokens": meter.HUME_LIFETIME},
    "words_reader": {m: {"calls": sum(1 for x in llm if x["model"] == m), "usd": round(sum(x["usd"] for x in llm if x["model"] == m), 4),
                         "usd_per_call_mean": round(st.mean([x["usd"] for x in llm if x["model"] == m]), 5)}
                     for m in sorted({x["model"] for x in llm})},
    "totals_usd": {s: round(sum(r.get("usd") or 0 for r in calls if r["service"] == s), 4) for s in sorted({r["service"] for r in calls})},
    "calls": [{k: r.get(k) for k in ("at", "service", "kind", "purpose", "tokens", "usd", "run_id")} for r in calls],
}
rows_total = sum(p["tokens"] for p in out["per_run"] if p["model"] == "hume")
assert rows_total == hume_tokens and sum(p["calls"] for p in out["per_run"] if p["model"] == "hume") == len(tok), \
    f"per-run Hume rows ({rows_total} tokens) do not add up to the total ({hume_tokens} tokens, {len(tok)} requests)"
(meter.DIR.parent / "results").mkdir(exist_ok=True)
(meter.DIR.parent / "results" / "costs.json").write_text(json.dumps(out, indent=1))
print(json.dumps({k: out[k] for k in ("hume", "words_reader", "totals_usd")}, indent=1))
print(json.dumps(out["per_run"], indent=0)[:3000])
