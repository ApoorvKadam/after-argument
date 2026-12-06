"""Step 6. Re-transcribe every cut clip: the start must match the justice's first words, the end must match the recognized words just
before the cut. Both ends are checked; results in clips/verify.json."""
import json, re, subprocess
import numpy as np
from faster_whisper import WhisperModel
norm = lambda s: re.sub(r"[^a-z0-9']", "", s.lower())
m = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=6, download_root="/hf")
C = json.load(open("/w/clips/clips.json"))
res = {}
for d, v in C.items():
    for c in v["clips"]:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", f"/w/clips/{c['clip']}.mp3", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
        a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        segs, _ = m.transcribe(a, beam_size=1, language="en", condition_on_previous_text=False)
        got = [norm(w) for s in segs for w in s.text.split() if norm(w)]
        want_first = [norm(w) for w in c["first"].split() if norm(w)][:3]
        want_last = [norm(w) for w in c["last"] if norm(w)][-3:]
        ok_first = sum(w in got[:10] for w in want_first) >= max(1, len(want_first) - 1)
        ok_last = sum(w in got[-10:] for w in want_last) >= max(1, len(want_last) - 1)
        res[c["clip"]] = {"first_ok": ok_first, "last_ok": ok_last, "head": " ".join(got[:6]), "tail": " ".join(got[-6:])}
    print(d, "clips", len(v["clips"]), "both ends ok", sum(res[c["clip"]]["first_ok"] and res[c["clip"]]["last_ok"] for c in v["clips"]), flush=True)
json.dump(res, open("/w/clips/verify.json", "w"), indent=0)
