"""Runs scripts/court_words.py unchanged (same prompt, schema, effort, cache and ledger) with an OpenAI model in place of
Claude. Only OPENAI_API_KEY is needed.
Usage: python scripts/court_words_openai.py <model> <words_only|words_and_timing> <clip ids file> <out name>"""
import json
import os
import runpy
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import meter       # noqa: E402

PRICE = {"gpt-6-luna": (0.10e-6, 0.50e-6), "gpt-6.1-terra": (1e-6, 5e-6), "gpt-6.2-sol": (2e-6, 10e-6)}   # USD per token in/out (OpenAI's pricing page, 2026-12-02)
CAP_USD = 2.0


def _post(body):
    req = urllib.request.Request("https://api.openai.com/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"], "Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=180))


def openai_llm(model, system, user, schema, max_tokens=4000, effort="low"):
    """meter.llm for an OpenAI model: cached by model, prompt and input; refused once the model has spent CAP_USD."""
    req = {"system": system, "schema": schema, "max_tokens": max_tokens, "effort": effort}
    k = meter.key(model, req, user.encode())
    hit = meter.cached("llm", k)
    if hit:
        return hit
    pin, pout = PRICE[model]
    with meter._lock:
        _, used = meter.spent(model)
        if used >= CAP_USD:
            raise meter.CapReached(f"{model} cap: ${used:.2f}")
    body = {"model": model, "max_completion_tokens": max_tokens, "reasoning_effort": effort,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "answers", "strict": True, "schema": schema}}}
    t0 = time.monotonic()
    try:
        r = _post(body)
    except urllib.error.HTTPError as e:
        msg = e.read().decode()[:300]
        if e.code == 400 and "reasoning_effort" in msg:      # a model without reasoning settings: the same request without it
            body.pop("reasoning_effort")
            t0 = time.monotonic()
            r = _post(body)
        else:
            raise RuntimeError(f"{model} HTTP {e.code}: {msg}")
    u = r.get("usage") or {}
    usd = round(u.get("prompt_tokens", 0) * pin + u.get("completion_tokens", 0) * pout, 6)
    meter._log({"kind": model, "key": k, "tokens": u.get("total_tokens"), "usd": usd})          # paid even if unusable
    out = {"answer": json.loads(r["choices"][0]["message"]["content"] or "{}"), "model": model,
           "input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens"), "usd": usd,
           "latency_ms": round((time.monotonic() - t0) * 1000)}
    meter._store("llm", k, out)
    return out


if __name__ == "__main__":
    meter.llm = openai_llm
    model, by, clips, out = sys.argv[1:5]
    sys.argv = ["court_words.py", model, by, "all", clips, out]
    runpy.run_path(str(ROOT / "scripts" / "court_words.py"), run_name="__main__")
