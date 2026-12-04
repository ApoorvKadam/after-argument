"""Step 1. Download each argument's recording (MP3) and official transcript (PDF) from supremecourt.gov into the work folder
(/w), with names and argument dates in cases.json. Usage: python 1_fetch_arguments.py 2025:24-924 2026:25-170 ..."""
import urllib.request, re, html, json, sys, os
B = "https://www.supremecourt.gov/oral_arguments/"
def get(u, raw=False):
    d = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 (research script)"}), timeout=180).read()
    return d if raw else d.decode("utf-8", "replace")
out = json.load(open("/w/cases.json")) if os.path.exists("/w/cases.json") else {}
for spec in sys.argv[1:]:
    term, d = spec.split(":")
    a = get(B + f"argument_audio/{term}"); t = get(B + f"argument_transcript/{term}")
    names = dict(re.findall(rf"audio/{term}/([^']+)'>[^<]+</a></span> <span style='display:block;'>([^<]+)</span>", a))
    argued = dict(re.findall(rf"audio/{term}/([^']+)'>[^<]+</a></span> <span[^>]*>[^<]+</span></td>\s*<td[^>]*>([^<]+)</td>", a))
    trs = {dd: p for p, dd in re.findall(rf"href='\.\./(argument_transcripts/{term}/[^']+\.pdf)'[^>]*>([^<]+)</a>", t)}
    page = get(B + f"audio/{term}/" + d)
    mp3 = re.search(r'(https?://[^"\']+\.mp3|/media/audio/mp3files/[^"\']+\.mp3)', page)
    mp3u = mp3.group(1) if mp3 else None
    if mp3u and mp3u.startswith("/"): mp3u = "https://www.supremecourt.gov" + mp3u
    pdfu = B + trs[d] if d in trs else None
    out[d] = {"term": term, "name": html.unescape(names.get(d, "")), "argued": argued.get(d, "").strip(), "audio_page": B + f"audio/{term}/" + d, "mp3": mp3u, "transcript": pdfu}
    for url, dst in ((mp3u, f"/w/{d}.mp3"), (pdfu, f"/w/{d}.pdf")):
        if url and not os.path.exists(dst):          # written whole or not at all, so a failed download is fetched again
            data = get(url, raw=True)
            open(dst + ".part", "wb").write(data)
            os.replace(dst + ".part", dst)
    print(d, out[d], flush=True)
json.dump(out, open("/w/cases.json", "w"), indent=1)
