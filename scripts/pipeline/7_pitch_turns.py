"""Step 7. Each justice's pitch toward each side, measured locally (Praat through parselmouth), never used to look up votes.
Per justice turn: trim 0.3 s at both ends (1.0 s where the transcript shows an interruption, "--"), Praat autocorrelation pitch
(75 to 500 Hz, 10 ms), keep confidently voiced frames (strength 0.5 or more), take the median in semitones. Normalise within each
justice across all three hearings (z score of turn medians). Spread = mean z toward the petitioner side minus toward the respondent."""
import json, sys, subprocess, math, statistics as st
import numpy as np, parselmouth
def pcm(p):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
rows = []
for d in sys.argv[1:]:
    a = pcm(f"/w/{d}.mp3")
    turns = json.load(open(f"/w/{d}.turns_timed.json"))
    for i, t in enumerate(turns):
        if "JUSTICE" not in t["speaker"] or "start" not in t or t.get("matched", 0) < 0.6: continue
        cut_in = 1.0 if i > 0 and turns[i - 1]["text"].rstrip().endswith("--") else 0.3
        cut_out = 1.0 if t["text"].rstrip().endswith("--") else 0.3
        s, e = t["start"] + cut_in, t["end"] - cut_out
        if e - s < 1.0: continue
        seg = a[int(s * 16000): int(e * 16000)]
        p = parselmouth.Sound(seg, sampling_frequency=16000).to_pitch_ac(time_step=0.01, pitch_floor=75, pitch_ceiling=500)
        f = p.selected_array["frequency"]; strength = p.selected_array["strength"]
        v = f[(f > 0) & (strength >= 0.5)]
        if len(v) < 20: continue
        side = "petitioner" if t["side"] in ("petitioner", "rebuttal") else t["side"]
        rows.append({"case": d, "justice": t["speaker"], "side": side, "secs": round(e - s, 1), "frames": int(len(v)),
                     "st": round(float(np.median(12 * np.log2(v / 100.0))), 3)})
by_j = {}
for r in rows: by_j.setdefault(r["justice"], []).append(r["st"])
for r in rows:
    xs = by_j[r["justice"]]; sd = st.pstdev(xs) or 1.0
    r["z"] = round((r["st"] - st.mean(xs)) / sd, 3)
table = []
for d in sys.argv[1:]:
    for j in sorted({r["justice"] for r in rows if r["case"] == d}):
        pet = [r["z"] for r in rows if r["case"] == d and r["justice"] == j and r["side"] == "petitioner"]
        res = [r["z"] for r in rows if r["case"] == d and r["justice"] == j and r["side"] == "respondent"]
        table.append({"case": d, "justice": j, "n_pet": len(pet), "n_resp": len(res),
                      "z_pet": round(st.mean(pet), 2) if pet else None, "z_resp": round(st.mean(res), 2) if res else None,
                      "spread": round(st.mean(pet) - st.mean(res), 2) if pet and res else None})
json.dump({"turns": rows, "table": table}, open("/w/clips/pitch.json", "w"), indent=1)
for t in table: print(t, flush=True)
both = [t for t in table if t["n_pet"] >= 3 and t["n_resp"] >= 3]
print("cells with 3+ turns on both sides:", len(both), "of", len(table))
print("abs spread >= 0.5 SD:", sum(abs(t["spread"]) >= 0.5 for t in both), "| >= 1.0 SD:", sum(abs(t["spread"]) >= 1.0 for t in both))
print("median abs spread:", round(st.median([abs(t["spread"]) for t in both]), 2) if both else None)
