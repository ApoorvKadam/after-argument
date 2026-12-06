"""Calls to the Audio Decisions API. The key stays on the server (HUME_API_KEY)."""
import os
import functools
import subprocess
import time
from pathlib import Path

from hume_audio_decisions import DecisionsClient, DecisionsRequest

PRICE_PER_TOKEN = 0.47 / 1_000_000   # USD, Hume billing page, 2026-11
MAX_S = 300.0
def available():
    return bool(os.environ.get("HUME_API_KEY"))


# What a visitor reads for each error Hume returns (errors page: branch on `code`, else on the status; log `message`).
APP_FAULT = "Hume refused the request this app built, so the fault is in the app, not in your file."
PLAIN = {"message_invalid": APP_FAULT, "question_invalid": APP_FAULT, "unsupported_media_type": APP_FAULT, 404: APP_FAULT,
         "audio_decode_failed": "Hume could not decode this audio.",
         "audio_format_unsupported": "Hume takes WAV or MP3 only.",
         "audio_too_short": "The recording is shorter than one second.",
         "audio_too_long": "The recording is longer than five minutes.",
         "payload_too_large": "The recording is over Hume's 25 MB limit.",
         401: "The server's Hume key was refused.", 402: "The project's Hume account cannot take requests.",
         403: "The project's Hume account cannot take requests.", 429: "Hume is busy right now; try again later.",
         503: "Hume is busy right now; try again later.", 500: "Hume failed on this request; try again later."}


def plain_error(e):
    """One line for the page from an SDK error; the status, code, param, message and request_id go to the server log."""
    body = getattr(e, "body", None)
    if hasattr(body, "model_dump"):                 # the SDK gives its typed error body, not a dict
        body = body.model_dump(mode="json")
    body = body if isinstance(body, dict) else {}
    status = getattr(e, "status_code", None)
    headers = {str(k).lower(): v for k, v in (getattr(e, "headers", None) or {}).items()}
    print("hume error", status, body.get("code"), body.get("param"), body.get("request_id") or headers.get("x-request-id"),
          body.get("message"), flush=True)
    wait = str(headers.get("retry-after", ""))
    if status in (429, 503) and wait.isdigit():
        return f"Hume is busy right now; try again in {wait} seconds."
    return PLAIN.get(body.get("code")) or PLAIN.get(status) or "Hume could not answer this recording; try another file."


FF_TIMEOUT = 120   # seconds for any ffprobe or ffmpeg check, so a malformed upload cannot hold a worker


def silent(path, floor_db=-50.0):
    """True when the loudest sample is below floor_db: the docs say to skip silent or nearly silent files."""
    log = subprocess.run(["ffmpeg", "-v", "info", "-protocol_whitelist", "file", "-i", str(path), "-af", "volumedetect",
                          "-f", "null", "-"], capture_output=True, text=True, check=True, timeout=FF_TIMEOUT).stderr
    peak = [float(x.split("max_volume:")[1].split()[0]) for x in log.splitlines() if "max_volume:" in x]
    return not peak or peak[0] < floor_db


def ask(wav_path, request):
    """One request for one clip of 1 s to 5 min. Returns what we store: answers, run_id, tokens, latency, cost."""
    client = DecisionsClient(max_retries=2)      # the SDK retries 429, 408, 409 and server errors, waiting Retry-After
    started = time.monotonic()
    with open(wav_path, "rb") as audio:
        res = client.decisions.create(file=(Path(wav_path).name, audio, "audio/wav"),
                                      request=DecisionsRequest.model_validate(request))
    return record(res, round((time.monotonic() - started) * 1000), request)


def record(res, latency_ms, request):
    """What we keep from one response: every answer as plain JSON, the run id, tokens, time and cost."""
    tokens = res.received.input_tokens if res.received else None
    return {
        "run_id": res.run_id,
        "answers": {k: v.model_dump() for k, v in res.answers.items()},
        "input_tokens": tokens,
        "latency_ms": latency_ms,
        "cost_usd": round(tokens * PRICE_PER_TOKEN, 6) if tokens else None,
        "request": request,
    }


# Containers an upload may be. Playlists and concat lists are refused: ffmpeg would follow them to other files or URLs.
ALLOWED_FORMATS = {"wav", "mp3", "ogg", "flac", "aac", "matroska", "webm", "mov", "mp4", "m4a", "3gp", "3g2", "mj2",
                   "amr", "aiff", "caf", "asf", "avi", "opus", "mpegts", "flv"}


def check_upload(path):
    """Refuse anything that is not plainly an audio or video file before ffmpeg decodes it."""
    out = subprocess.run(["ffprobe", "-v", "error", "-protocol_whitelist", "file", "-show_entries", "format=format_name",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=FF_TIMEOUT).stdout.strip()
    if not out or not set(out.split(",")) & ALLOWED_FORMATS:
        raise ValueError("That file is not an audio or video recording.")


def to_wav(src, dst, start=None, end=None, cap_s=None):
    """Any audio or video file to 16 kHz mono WAV, optionally one stretch of it. Local files only.
    cap_s stops decoding a file after that many seconds, so an upload cannot run the decoder for hours."""
    cmd = ["ffmpeg", "-loglevel", "error", "-y", "-protocol_whitelist", "file"]
    if start is not None:
        cmd += ["-ss", str(start), "-to", str(end)]
    cmd += ["-i", str(src)] + (["-t", str(cap_s)] if cap_s else [])
    subprocess.run(cmd + ["-map_metadata", "-1", "-ac", "1", "-ar", "16000", "-sample_fmt", "s16", str(dst)], check=True, timeout=600)


def duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True, timeout=FF_TIMEOUT).stdout
    return float(out)


def pause_cuts(wav, total, target=150.0):
    """Cut points for an uploaded file over 5 minutes: the quietest pause near every target seconds.
    Uploads have no transcript, so pauses come from ffmpeg's silence detector."""
    log = subprocess.run(["ffmpeg", "-i", str(wav), "-af", "silencedetect=noise=-35dB:d=0.4", "-f", "null", "-"],
                         capture_output=True, text=True, timeout=FF_TIMEOUT).stderr
    starts = [float(x.split("silence_start: ")[1].split()[0]) for x in log.splitlines() if "silence_start" in x]
    ends = [float(x.split("silence_end: ")[1].split()[0]) for x in log.splitlines() if "silence_end" in x]
    mids = [(a + b) / 2 for a, b in zip(starts, ends)]
    cuts, a = [], 0.0
    while total - a > MAX_S:
        near = [m for m in mids if a + 60 <= m <= a + MAX_S]
        b = min(near, key=lambda m: abs(m - (a + target))) if near else a + MAX_S   # a hard cut when no pause is near
        b = min(b, total - 5.0)                     # the last part is kept 5 s or longer
        cuts.append((a, b))
        a = b
    return cuts + [(a, total)]


MAX_UPLOAD_S = 10 * 60


def prepare(upload_path, tmp):
    """Upload and ask, before any call: check the file, convert it to 16 kHz mono WAV, measure the decoded audio and
    cut anything over 5 minutes at pauses. Returns (wav, seconds, spans) with spans in absolute seconds."""
    check_upload(upload_path)
    wav = Path(tmp) / "full.wav"
    to_wav(upload_path, wav, cap_s=MAX_UPLOAD_S + 1)
    total = duration(wav)
    return wav, total, (pause_cuts(wav, total) if total > MAX_S else [(0.0, total)])


def estimate(seconds, spec):
    """Input tokens for one request, from Hume's free estimate; a conservative fallback when the estimate is unavailable."""
    try:
        r = DecisionsClient(max_retries=2).decisions.input_tokens(audio_duration_ms=int(seconds * 1000), questions=spec["questions"],
                                                                  context=spec.get("context"))
        return int(r.estimated_input_tokens)
    except Exception as e:
        print("hume estimate unavailable, using the fallback", type(e).__name__, getattr(e, "status_code", None), flush=True)
        return int(seconds * 110) + 600


@functools.cache
def wave(path, n=120):
    """Loudness of one clip in n slices (8 kHz root mean square, scaled by the loudest), for the label page's player."""
    import array
    import math
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True, check=True, timeout=FF_TIMEOUT).stdout
    a = array.array("h")
    a.frombytes(raw[: len(raw) // 2 * 2])
    step = max(1, len(a) // n)
    out = []
    for i in range(n):
        seg = a[i * step: (i + 1) * step: 4]
        out.append(math.sqrt(sum(x * x for x in seg) / len(seg)) if seg else 0.0)
    top = max(out) or 1.0
    return [round(v / top, 3) for v in out]
