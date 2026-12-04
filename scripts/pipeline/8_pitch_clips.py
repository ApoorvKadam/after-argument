"""Step 8. Each cut exchange's pitch against the justice's own usual pitch (z score of turn medians from step 7), into
clips/pitch_clips.json."""
import json, subprocess, statistics as st
import numpy as np, parselmouth
def pcm(p):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
P = json.load(open("/w/clips/pitch.json"))
base = {}
for r in P["turns"]: base.setdefault(r["justice"], []).append(r["st"])
C = json.load(open("/w/clips/clips.json"))
out = {}
for d, v in C.items():
    a = pcm(f"/w/{d}.mp3")
    turns = json.load(open(f"/w/{d}.turns_timed.json"))
    for c in v["clips"]:
        t = min((t for t in turns if "start" in t and t["speaker"] == c["justice"]), key=lambda t: abs(t["start"] - (c["start"] + 0.3)))
        s, e = t["start"] + 0.3, min(t["end"], c["end"]) - 0.3
        z = None
        if e - s >= 1.0:
            p = parselmouth.Sound(a[int(s*16000):int(e*16000)], sampling_frequency=16000).to_pitch_ac(time_step=0.01, pitch_floor=75, pitch_ceiling=500)
            f = p.selected_array["frequency"]; g = p.selected_array["strength"]; vv = f[(f > 0) & (g >= 0.5)]
            if len(vv) >= 20 and base.get(c["justice"]):     # no baseline when step 7 kept none of this justice's turns
                semi = float(np.median(12 * np.log2(vv / 100.0)))
                xs = base[c["justice"]]; z = round((semi - st.mean(xs)) / (st.pstdev(xs) or 1), 3)
        out[c["clip"]] = {"z": z, "justice_secs": round(e - s, 1)}
json.dump(out, open("/w/clips/pitch_clips.json", "w"), indent=0)
print("clips with pitch z:", sum(v["z"] is not None for v in out.values()), "of", len(out))
