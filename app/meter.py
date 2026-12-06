"""Every paid call goes through here: answers are cached by what was asked, and spending stops at fixed caps.

Cache key = model + the full request (context, questions, parameters, prompt) + the SHA-256 of the exact audio or text input,
so the same question on the same input reuses its saved answer. Each paid call is appended to a ledger with its tokens and
dollars; a call that would pass its cap is refused before it is sent. Caps: Hume 950,000 input tokens lifetime (850,000
for the evaluation batch); language models $10 or less each, with a warning at $6."""
import hashlib
import json
import os
import threading
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIR = Path(os.environ.get("AA_CACHE_DIR") or ROOT / "data" / "court" / "cache")
LEDGER = DIR / "ledger.jsonl"
SAVED = Path(os.environ.get("AA_SAVED_DIR") or "/etc/secrets")   # the sample turns' saved answers, kept out of the public repository
HUME_LIFETIME = int(os.environ.get("AA_HUME_LIFETIME", "950000"))   # the deployed copy sets its own (it starts from an empty ledger)
HUME_BATCH = 850_000
LLM_CAP_USD = {"claude-opus-5-5": 10.0, "claude-sonnet-5-5": 5.0, "claude-haiku-5-5": 2.0}
LLM_WARN_USD = 6.0
PRICE = {"claude-opus-5-5": (4e-6, 20e-6), "claude-sonnet-5-5": (2e-6, 10e-6), "claude-haiku-5-5": (0.10e-6, 0.50e-6)}   # USD per token in/out (Anthropic's model page, 2026-12-01)
HUME_PRICE = 0.47e-6
_lock = threading.Lock()
_key_locks = defaultdict(threading.Lock)   # one lock per request key, kept for the life of the process


class CapReached(RuntimeError):
    pass


def refused_before_listening(e):
    """True when Hume refused a request before listening to it (a 4xx other than a timeout), so it was not billed. The SDK
    retries 429, 408, 409 and server errors under one reservation, so the status is the last attempt's: a server error that
    was billed before a retry would not be counted."""
    code = getattr(e, "status_code", None)
    return isinstance(code, int) and 400 <= code < 500 and code != 408


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def file_sha(path_or_file):
    """SHA-256 of a file read 1 MB at a time, so an upload is never held in memory whole."""
    fh = open(path_or_file, "rb") if isinstance(path_or_file, (str, Path)) else path_or_file
    h = hashlib.sha256()
    try:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    finally:
        if fh is not path_or_file:
            fh.close()
    return h.hexdigest()


def key(model, request, input_bytes=None, digest=None):
    """The cache key; digest, when given, is the input's SHA-256 already computed (file_sha)."""
    return sha(model + "\n" + json.dumps(request, sort_keys=True) + "\n" + (digest or sha(input_bytes)))


def cached(kind, k):
    p = DIR / kind / f"{k}.json"
    if kind == "hume" and not p.exists():       # a saved answer: under its key, or with a leading "saved_" on a host that refuses a file name starting with a digit
        p = next((q for q in (SAVED / f"{k}.json", SAVED / f"saved_{k}.json") if q.exists()), p)
    return json.loads(p.read_text()) if p.exists() else None


def _store(kind, k, value):
    p = DIR / kind / f"{k}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=1))
    os.replace(tmp, p)


def spent(kind):
    """(tokens, dollars) already paid for one kind of call, from the ledger."""
    if not LEDGER.exists():
        return 0, 0.0
    t = d = 0
    for line in LEDGER.open():
        r = json.loads(line)
        if r["kind"] == kind:
            t += r.get("tokens") or r.get("reserved") or 0
            d += r.get("usd") or 0.0
    return t, d


def _log(row):
    """Append one paid call (or a Hume reservation) to the ledger; AA_PURPOSE names the run it belongs to."""
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a") as fh:
        fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "purpose": os.environ.get("AA_PURPOSE", ""), **row}) + "\n")


def hume(audio_path, request, estimate_tokens, cap=HUME_LIFETIME):
    """One Hume request, cached. The audio is converted first; then estimate_tokens (the free estimate) is reserved against the
    cap and the request is sent. Requests for the same key wait for each other and reuse a saved answer."""
    import tempfile
    from app import hume as h
    k = key("hume-audio-decisions", request, digest=file_sha(audio_path))
    with _lock:                 # the per-key lock is created under the shared lock, so one key never gets two
        kl = _key_locks[k]
    with kl:
        hit = cached("hume", k)
        if hit:
            return hit
        with tempfile.TemporaryDirectory() as tmp:     # the cache key is on the source file; Hume gets 16 kHz mono WAV
            wav = Path(tmp) / "clip.wav"
            h.to_wav(audio_path, wav)                  # before the reservation: a file that fails here was never sent
            with _lock:
                used, _ = spent("hume")
                if used + estimate_tokens > cap:
                    raise CapReached(f"Hume cap: {used} used + {estimate_tokens} estimated > {cap}")
                _log({"kind": "hume", "key": k, "reserved": estimate_tokens, "state": "reserved"})
            try:
                out = h.ask(wav, request)      # one reservation covers the request and the SDK's retries of it
            except Exception as e:
                if refused_before_listening(e):
                    _log({"kind": "hume", "key": k, "tokens": -estimate_tokens, "state": "released", "status": e.status_code})
                raise
        _store("hume", k, out)
        _log({"kind": "hume", "key": k, "tokens": (out.get("input_tokens") or estimate_tokens) - estimate_tokens,
              "usd": round((out.get("input_tokens") or estimate_tokens) * HUME_PRICE, 6), "state": "settled", "run_id": out.get("run_id")})
        return out


def llm(model, system, user, schema, max_tokens=4000, effort="low"):
    """One Claude call returning JSON, cached by model, prompt and input; refused past the model's dollar cap."""
    import anthropic
    req = {"system": system, "schema": schema, "max_tokens": max_tokens, "effort": effort}
    k = key(model, req, user.encode())
    hit = cached("llm", k)
    if hit:
        return hit
    cap = LLM_CAP_USD.get(model, 1.0)
    pin, pout = PRICE[model]             # a model without a price fails here rather than being priced at zero
    ceiling = (len(system) + len(user)) / 3 * pin + max_tokens * pout     # the most this call can cost (3 characters a token)
    with _lock:
        _, used = spent(model)
        if used + ceiling > cap:
            raise CapReached(f"{model} cap: ${used:.2f} spent + ${ceiling:.2f} at most > ${cap:.2f}")
    t0 = time.monotonic()
    res = anthropic.Anthropic(max_retries=2).messages.create(
        model=model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": user}],
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}})
    usd = round(res.usage.input_tokens * pin + res.usage.output_tokens * pout, 6)
    _log({"kind": model, "key": k, "tokens": res.usage.input_tokens + res.usage.output_tokens, "usd": usd})   # paid even if unusable
    text = next((b.text for b in res.content if b.type == "text"), "{}")
    out = {"answer": json.loads(text), "model": model, "input_tokens": res.usage.input_tokens,   # a refusal or cut-off reply raises here
           "output_tokens": res.usage.output_tokens, "usd": usd, "latency_ms": round((time.monotonic() - t0) * 1000)}
    _store("llm", k, out)
    _, total = spent(model)
    if total >= LLM_WARN_USD and total - usd < LLM_WARN_USD:
        print(f"WARNING: {model} passed ${LLM_WARN_USD:.0f} (now ${total:.2f}); check the spending caps", flush=True)
    return out

