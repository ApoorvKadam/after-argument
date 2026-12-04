"""The upload path without the API: any file converts to 16 kHz mono, a long one splits at pauses, and non-audio is refused."""
import subprocess
from pathlib import Path

from app import court, hume


def tone(path, seconds):
    """A tone with a 1-second pause every 20 seconds, as AAC."""
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "aevalsrc=0.3*sin(440*2*PI*t)*gt(mod(t\\,20)\\,1):s=16000",
                    "-t", str(seconds), "-c:a", "aac", str(path)], check=True)


def test_long_file_converts_and_splits_at_pauses(tmp_path):
    src, wav = tmp_path / "long.m4a", tmp_path / "long.wav"
    tone(src, 420)
    hume.to_wav(src, wav)
    info = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate,channels", "-of", "csv=p=0", str(wav)],
                          capture_output=True, text=True).stdout.strip()
    assert info == "16000,1"
    total = hume.duration(wav)
    parts = hume.pause_cuts(wav, total)
    assert len(parts) >= 2 and parts[0][0] == 0 and abs(parts[-1][1] - total) < 0.01
    assert all(a2 == b1 for (_, b1), (a2, _) in zip(parts, parts[1:]))   # contiguous, absolute times
    assert all(1 <= b - a <= hume.MAX_S for a, b in parts)


def test_playlists_and_non_audio_are_refused(tmp_path):
    playlist = tmp_path / "upload"
    playlist.write_text("#EXTM3U\n#EXTINF:10,\nfile:///etc/passwd\n")      # an HLS playlist pointing at a local file
    try:
        hume.check_upload(playlist)
        raise AssertionError("a playlist was accepted")
    except ValueError:
        pass
    hume.check_upload(next(Path(court.DATA / "clips").glob("*.mp3")))         # a real recording passes


def test_a_long_file_without_pauses_never_leaves_a_last_part_under_five_seconds(tmp_path):
    wav = tmp_path / "tone.wav"      # 300.5 s with no pause: the hard cut leaves a last part of 5 s
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=300.5:sample_rate=16000", str(wav)], check=True)
    parts = hume.pause_cuts(wav, hume.duration(wav))
    assert len(parts) == 2 and all(5.0 <= b - a <= 300 for a, b in parts), parts


def test_every_ffmpeg_call_has_a_timeout():
    """A malformed upload cannot hold a worker: every subprocess call in app/hume.py passes a timeout."""
    import ast
    from pathlib import Path
    calls = [n for n in ast.walk(ast.parse(Path(hume.__file__).read_text())) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "run"]
    assert calls and all(any(k.arg == "timeout" for k in c.keywords) for c in calls)


def test_ts_and_flv_are_accepted_and_a_failed_silence_check_raises(tmp_path):
    for ext in ("ts", "flv"):
        f = tmp_path / f"clip.{ext}"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2", str(f)], check=True)
        hume.check_upload(f)
    junk = tmp_path / "notes.txt"
    junk.write_text("not audio")
    try:
        hume.silent(junk)
        raise AssertionError("a file ffmpeg cannot read was taken as silent")
    except subprocess.CalledProcessError:
        pass


def test_the_wav_sent_carries_no_metadata(tmp_path):
    src, wav = tmp_path / "tagged.mp3", tmp_path / "out.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=2", "-metadata", "title=x", "-metadata",
                    "comment=" + "y" * 5000, str(src)], check=True)
    hume.to_wav(src, wav)
    tags = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags", "-of", "json", str(wav)], capture_output=True, text=True).stdout
    assert '"title"' not in tags and "yyyy" not in tags
