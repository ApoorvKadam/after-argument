"""Build data/court/ from the aligned hearings: hearings.json, the clips, manifest.json (words and timing per exchange).
Run after the steps in scripts/pipeline. Usage: python3 scripts/court_build.py <work folder of the seven arguments> <work folder of the
three 2023-term development arguments>"""
import json, re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "court"
W, P = Path(sys.argv[1]), Path(sys.argv[2])
STATUS = {"24-924": "decided", "24-808": "decided", "24-724": "decided", "24-758": "decided",
          "25-170": "pending", "25-498": "pending", "25-459": "pending", "23-50": "development", "23-51": "development", "22-1218": "development"}


def counsel(marks):
    out = {}
    for m in marks:
        if m.startswith("REBUTTAL"):
            continue
        name = re.sub(r"^ORAL ARGUMENT OF ", "", m).split(" ON BEHALF")[0].split(" FOR THE UNITED")[0].title()
        side = "petitioner" if "PETITIONER" in m else "respondent" if "RESPONDENT" in m else "amicus"
        out.setdefault(side, []).append(name + (" (United States, amicus)" if "UNITED STATES" in m else ""))
    return out


def window_text(t, end):
    """The words of a turn that fall inside the clip: all of them when the turn ends before the cut, else the share spoken
    before it (by time, since words are not timed one by one in the stored turns)."""
    words = t["text"].split()
    if "end" not in t or t["end"] <= end:
        return " ".join(words)
    frac = max(0.0, min(1.0, (end - t["start"]) / max(0.1, t["end"] - t["start"])))
    return " ".join(words[: max(1, int(len(words) * frac))]) + " ..."


def qp_text(t):
    """The Court's question presented, word for word, without the filing header (docket, decision below, cert date) and the
    lower-court number at the end."""
    if not t:
        return None
    m = re.search(r"(IN ADDITION TO THE QUESTION PRESENTED.*|QUESTIONS? PRESENTED:.*)", t)
    t = m.group(1) if m else t
    t = re.sub(r"^QUESTIONS? PRESENTED:\s*", "", t)
    return re.split(r"\s+LOWER COURT CASE NUMBER", t)[0].strip()


def qp_meta(t):
    """From the Court's question-presented page: the court below, the grant date and the question's final sentence."""
    if not t:
        return {}
    below = re.search(r"DECISION BELOW:\s*(.+?)\s+(?:CERT\. GRANTED|IN ADDITION|QUESTION)", t)
    granted = re.search(r"CERT\. GRANTED\s*([0-9/]+)", t)
    q = qp_text(t) or ""
    sentences = re.split(r"(?<=[.?])\s+(?=[A-Z])", q)
    ask = next((s for s in reversed(sentences) if s.strip().endswith("?")), sentences[-1] if sentences else "")
    ask = re.sub(r"^.*QUESTIONS? PRESENTED:\s*", "", ask.strip())
    ask = re.sub(r"^(The question presented is|The questions presented are|The question is|The question here is):?\s*", "", ask)
    return {"qp_below": below.group(1) if below else None, "qp_granted": granted.group(1) if granted else None, "qp_question": ask}


cases = {**json.load(open(P / "cases.json")), **json.load(open(W / "cases.json"))}
qp = json.load(open(W / "qp.json"))
hearings, manifest = {}, []
(OUT / "clips").mkdir(parents=True, exist_ok=True)
for src, role in ((W, "eval"), (P, "dev")):
    clips = json.load(open(src / "clips" / "clips.json"))
    verify = json.load(open(src / "clips" / "verify.json"))
    verify = verify if isinstance(verify, dict) else {v["clip"]: v for v in verify}
    pitch = json.load(open(src / "clips" / "pitch_clips.json")) if (src / "clips" / "pitch_clips.json").exists() else {}
    for d, v in clips.items():
        turns = json.load(open(src / f"{d}.turns_timed.json"))
        marks = json.load(open(src / f"{d}.turns.json"))["marks"] if (src / f"{d}.turns.json").exists() else []
        c0 = cases.get(d, {})
        hearings[d] = {"name": c0.get("name", d), "term": c0.get("term", "2023"), "argued": c0.get("argued", ""), "status": STATUS[d],
                       "audio_page": c0.get("audio_page"), "transcript": c0.get("transcript"), "counsel": counsel(marks),
                       "qp_url": qp.get(d, {}).get("url"), "qp": qp_text(qp.get(d, {}).get("text")), "exposure": 17600000,
                       **qp_meta(qp.get(d, {}).get("text"))}
        keep = None
        if role == "dev":      # 12 development clips: per 2023 hearing, the first 2 verified exchanges to each side, in time order
            keep, n = set(), {}
            for c in sorted(v["clips"], key=lambda c: c["start"]):
                ok = (verify.get(c["clip"]) or {}).get("first_ok")
                if c["side"] in ("petitioner", "respondent") and ok and n.get(c["side"], 0) < 2:
                    keep.add(c["clip"]); n[c["side"]] = n.get(c["side"], 0) + 1
        for c in v["clips"]:
            if c["side"] not in ("petitioner", "respondent") or (keep is not None and c["clip"] not in keep):
                continue
            i = c.get("ji")
            if i is None:
                i = min(range(len(turns)), key=lambda k: abs(turns[k].get("start", -99) - (c["start"] + 0.3)) if turns[k]["speaker"] == c["justice"] else 9e9)
            j, a = turns[i], turns[i + 1]
            ver = verify.get(c["clip"], {})
            manifest.append({
                "clip": c["clip"], "docket": d, "role": role, "justice": c["justice"], "counsel": a["speaker"], "side": c["side"],
                "start": c["start"], "end": c["end"], "seconds": round(c["end"] - c["start"], 1),
                "justice_text": window_text(j, c["end"]), "counsel_text": window_text(a, c["end"]),
                "timing": {"justice_s": round(j["end"] - j["start"], 1), "pause_s": round(a["start"] - j["end"], 2),
                           "counsel_s_in_clip": round(min(a["end"], c["end"]) - a["start"], 1),
                           "justice_cut_off": j["text"].rstrip().endswith("--"), "counsel_cut_off": a["text"].rstrip().endswith("--")},
                "verified": bool(ver.get("first_ok")) and bool(ver.get("last_ok", ver.get("first_ok"))),
                "pitch_z": (pitch.get(c["clip"]) or {}).get("z")})
            shutil.copyfile(src / "clips" / f"{c['clip']}.mp3", OUT / "clips" / f"{c['clip']}.mp3")
for src in (W, P):
    for d in hearings:
        f = src / f"{d}.turns_timed.json"
        if not f.exists() or "lanes" in hearings[d]:
            continue
        lanes, last = [], None
        for t in json.load(open(f)):
            if "start" not in t:
                continue
            lane = "bench" if "JUSTICE" in t["speaker"] else t["side"] if t["side"] in ("petitioner", "respondent", "rebuttal") else "amicus"
            if last and last[2] == lane and t["start"] - last[1] < 2:
                last[1] = round(t["end"], 1)
            else:
                last = [round(t["start"], 1), round(t["end"], 1), lane]
                lanes.append(last)
        hearings[d]["lanes"] = lanes
        hearings[d]["length_s"] = round(max(x[1] for x in lanes), 1) if lanes else None
json.dump(hearings, open(OUT / "hearings.json", "w"), indent=1)
json.dump(manifest, open(OUT / "manifest.json", "w"), indent=0)
print("hearings", len(hearings), "clips", len(manifest), "verified", sum(m["verified"] for m in manifest),
      "with pitch", sum(m["pitch_z"] is not None for m in manifest))
