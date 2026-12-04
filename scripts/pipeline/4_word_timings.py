"""Step 4. Word timings for each recording with faster-whisper (base.en on CPU, model cached in /hf), into <docket>.words.json.
Usage: python 4_word_timings.py 24-924 ..."""
import json, sys, time, subprocess, gc
import numpy as np
from faster_whisper import WhisperModel
def pcm(p):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", p, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16)
m = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=6, download_root="/hf")
CH = 600 * 16000
for d in sys.argv[1:]:
    t0 = time.time()
    a = pcm(f"/w/{d}.mp3"); dur = len(a) / 16000
    words = []
    for off in range(0, len(a), CH):
        seg = (a[off: off + CH].astype(np.float32) / 32768.0)
        segs, info = m.transcribe(seg, word_timestamps=True, vad_filter=False, beam_size=1, condition_on_previous_text=False, language="en")
        base = off / 16000
        for s in segs:
            for w in (s.words or []):
                words.append([round(base + w.start, 2), round(base + w.end, 2), w.word.strip()])
        del seg; gc.collect()
        print(d, "chunk", int(base), "words so far", len(words), flush=True)
    json.dump({"duration": dur, "words": words}, open(f"/w/{d}.words.json", "w"))
    print(d, "words", len(words), "audio_s", round(dur), "took_s", round(time.time() - t0), flush=True)
    del a; gc.collect()
print("ALL DONE", flush=True)
