"""Cut each exchange's justice turn, the unit Hume hears: first word to last word from data/court/turn_times.json (the
aligned transcript), pauses inside the turn kept, 10 ms fades, 16 kHz mono WAV. A turn under 5 s is centred in silence to 5 s,
never padded with the audio around it, so counsel's voice cannot enter. Usage: python scripts/court_turns.py [clip ...]
-> data/court/turns/<clip>.wav"""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "court"
MIN_S = 5.0


def filters(seconds):
    """The ffmpeg audio filter for a turn of this length: fades, then silence on both sides when it is under 5 s."""
    af = f"afade=t=in:d=0.01,afade=t=out:st={max(0.0, seconds - 0.01):.3f}:d=0.01"
    pad = max(0.0, (MIN_S - seconds) / 2)
    return af + (f",adelay={round(pad * 1000)}:all=1,apad=whole_dur={MIN_S}" if pad else "")


def cut(clip, start, end, out_dir=DATA / "turns"):
    clip_start = {c["clip"]: c for c in json.loads((DATA / "manifest.json").read_text())}[clip]["start"]
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{clip}.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start - clip_start:.3f}", "-t", f"{end - start:.3f}",
                    "-i", str(DATA / "clips" / f"{clip}.mp3"), "-af", filters(end - start),
                    "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(out)], check=True)
    return out


if __name__ == "__main__":
    times = json.loads((DATA / "turn_times.json").read_text())
    for clip in sys.argv[1:] or sorted(times):
        cut(clip, *times[clip])
    print("cut", len(sys.argv[1:] or times))
