"""Step 3. Speaker turns from each transcript PDF, into <docket>.turns.json. Usage: python 3_parse_transcript.py 24-924 ..."""
import json, re, sys
import pypdf
SPK = re.compile(r"\b((?:CHIEF )?JUSTICE [A-Z]+|M(?:R|S|RS)\. [A-Z][A-Za-z'-]*[A-Z]|GENERAL [A-Z][A-Za-z'-]*[A-Z]):")
for d in sys.argv[1:]:
    r = pypdf.PdfReader(f"/w/{d}.pdf")
    lines = []
    for p in r.pages:
        for ln in (p.extract_text() or "").splitlines():
            s = ln.strip()
            # Page furniture: the header (printed in full, or as a bare "Official" on its own line), the reporter's footer, page numbers.
            if not s or re.search(r"Official - Subject to Final Review|Heritage Reporting Corporation|^\d+$|^Official$", s):
                continue
            s = re.sub(r"^\d{1,2}\s+", "", s)              # the line number at the left margin
            lines.append(s)
    text = " ".join(lines)
    text = re.sub(r"\s+", " ", text)
    a = text.find("P R O C E E D I N G S"); b = text.find("case was submitted")
    body = text[a + len("P R O C E E D I N G S"): b + len("case was submitted") if b > 0 else None]
    turns, side = [], "opening"
    marks = [(m.start(), m.group(0)) for m in re.finditer(r"(REBUTTAL ARGUMENT|ORAL ARGUMENT) OF [A-Za-z .'-]+? (ON BEHALF OF THE (PETITIONERS?|RESPONDENTS?)|FOR THE UNITED STATES,? AS AMICUS CURIAE,?( SUPPORTING (THE )?(PETITIONERS?|RESPONDENTS?|NEITHER PARTY|VACATUR))?|AS AMICUS CURIAE,? SUPPORTING (THE )?(PETITIONERS?|RESPONDENTS?))", body)]
    pieces = list(SPK.finditer(body))
    for i, m in enumerate(pieces):
        start, end = m.end(), (pieces[i + 1].start() if i + 1 < len(pieces) else len(body))
        for pos, mk in marks:
            if pos < m.start():
                side = ("rebuttal" if mk.startswith("REBUTTAL") else "petitioner" if "PETITIONER" in mk else "respondent" if "RESPONDENT" in mk else "amicus")
        utt = body[start:end]
        utt = re.sub(r"(REBUTTAL ARGUMENT|ORAL ARGUMENT) OF .*?(PETITIONERS?|RESPONDENTS?|NEITHER PARTY|VACATUR|AMICUS CURIAE)", " ", utt)
        turns.append({"speaker": m.group(1), "side": side, "text": re.sub(r"\s+", " ", utt).strip()})
    json.dump({"marks": [mk for _, mk in marks], "turns": turns}, open(f"/w/{d}.turns.json", "w"), indent=0)
    js = [t for t in turns if "JUSTICE" in t["speaker"]]
    print(d, "turns", len(turns), "justice turns", len(js), "sections", [mk[:70] for _, mk in marks])
    print("   speakers", sorted({t["speaker"] for t in turns}))
