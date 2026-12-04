"""Step 2. Each case's question presented, from the Court's PDF, into qp.json."""
import urllib.request, io, re, json, os, sys
import pypdf
out = json.load(open("/w/qp.json")) if os.path.exists("/w/qp.json") else {}
failed = []
for d in ["24-924", "24-808", "24-724", "24-758", "25-170", "25-498", "25-459"]:
    a, b = d.split("-")
    u = f"https://www.supremecourt.gov/qp/{a}-{int(b):05d}qp.pdf"
    try:
        data = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=60).read()
        t = re.sub(r"\s+", " ", " ".join((p.extract_text() or "") for p in pypdf.PdfReader(io.BytesIO(data)).pages)).strip()
        out[d] = {"url": u, "text": t}
        print(d, len(t), t[:220])
    except Exception as e:
        print(d, "ERR", u, str(e)[:80])
        failed.append(d)
json.dump(out, open("/w/qp.json", "w"), indent=1)     # earlier entries are kept when a refresh fails
sys.exit(1 if failed else 0)
