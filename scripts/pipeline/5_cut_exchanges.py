"""Step 5. Align the Court's transcript to the audio with word-timed recognition, then cut judge-to-advocate exchanges by a fixed rule.
Rule (fixed before any cut): a justice turn of 8 or more words, followed directly by an advocate's turn, both matched to the
recognized words at 0.6 or more (the share rounded to two places). The clip starts 0.3 s before the justice's first word (never
before the previous turn's last word) and ends 0.3 s after the advocate's last word. Past 45 s it ends at the widest pause of
0.25 s or more that falls between 15 s and 45 s; with no such pause the exchange is dropped. Clips under 8 s are dropped. 10 ms fades at both ends. Side = the section of the argument the justice spoke in."""
import json, re, sys, subprocess
from difflib import SequenceMatcher
norm = lambda s: re.sub(r"[^a-z0-9']", "", s.lower().replace("’", "'"))
out_all = {}
for d in sys.argv[1:]:
    W = json.load(open(f"/w/{d}.words.json"))["words"]
    turns = json.load(open(f"/w/{d}.turns.json"))["turns"]
    wt = [norm(w[2]) for w in W]
    T, owner = [], []
    for i, t in enumerate(turns):
        for tok in t["text"].split():
            n = norm(tok)
            if n: T.append(n); owner.append(i)
    sm = SequenceMatcher(None, T, wt, autojunk=False)
    tmap = {}
    for a, b, n in sm.get_matching_blocks():
        for k in range(n): tmap[a + k] = b + k
    per = {}
    for ti, i in enumerate(owner): per.setdefault(i, []).append(ti)
    for i, t in enumerate(turns):
        idx = per.get(i, [])
        hit = [tmap[x] for x in idx if x in tmap]
        t["words"] = len(idx); t["matched"] = round(len(hit) / len(idx), 2) if idx else 0
        if hit:
            t["start"], t["end"] = W[hit[0]][0], W[hit[-1]][1]
            t["wi"] = (hit[0], hit[-1])
    clips = []
    for i in range(len(turns) - 1):
        j, a = turns[i], turns[i + 1]
        if "JUSTICE" not in j["speaker"] or "JUSTICE" in a["speaker"]: continue
        if j["words"] < 8 or j.get("matched", 0) < 0.6 or a.get("matched", 0) < 0.6 or "start" not in j or "start" not in a: continue
        prev_end = turns[i - 1].get("end", 0) if i > 0 else 0
        s = max(j["start"] - 0.3, prev_end)
        e = a["end"] + 0.3
        if e - s > 45:
            lo, hi = a["wi"]
            best, gap = None, 0
            for k in range(lo, hi):
                if W[k][1] - s > 45: break
                g = W[k + 1][0] - W[k][1]
                if g >= 0.25 and W[k][1] - s >= 15 and g >= gap: best, gap = k, g
            if best is None: continue
            e = W[best][1] + min(0.3, gap / 2)
        if e - s < 8: continue
        side = "petitioner" if j["side"] in ("petitioner", "rebuttal") else j["side"]
        cid = f"{d}_{len(clips)+1:02d}"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{s:.2f}", "-to", f"{e:.2f}", "-i", f"/w/{d}.mp3", "-ac", "1", "-ar", "16000",
                        "-af", f"afade=t=in:d=0.01,afade=t=out:st={e - s - 0.01:.2f}:d=0.01", f"/w/clips/{cid}.mp3"], check=True)
        clips.append({"clip": cid, "case": d, "justice": j["speaker"], "advocate": a["speaker"], "side": side, "start": round(s, 2), "end": round(e, 2), "ji": i, "ai": i + 1,
                      "last": [w[2] for w in W if w[1] <= e][-4:],
                      "first": " ".join(j["text"].split()[:4]), "last_turn_words": a["text"].split()[-4:], "justice_text": j["text"][:200]})
    secs = {}
    for t in turns:
        if "JUSTICE" in t["speaker"] and "start" in t:
            side = "petitioner" if t["side"] in ("petitioner", "rebuttal") else t["side"]
            secs.setdefault(t["speaker"], {}).setdefault(side, 0.0)
            secs[t["speaker"]][side] = round(secs[t["speaker"]][side] + (t["end"] - t["start"]), 1)
    json.dump(turns, open(f"/w/{d}.turns_timed.json", "w"), indent=0)
    out_all[d] = {"clips": clips, "justice_seconds": secs, "turn_match": round(sum(t.get("matched", 0) for t in turns) / len(turns), 3),
                  "turns_timed": sum("start" in t for t in turns), "turns": len(turns)}
    print(d, "turns timed", out_all[d]["turns_timed"], "/", len(turns), "mean match", out_all[d]["turn_match"], "clips", len(clips), flush=True)
json.dump(out_all, open("/w/clips/clips.json", "w"), indent=1)
