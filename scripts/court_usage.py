"""Tokens already billed in this key's organization (runs by anyone in it count): list every run (not billed) and sum
received.input_tokens. Prints counts only."""
from hume_audio_decisions import DecisionsClient

c = DecisionsClient(max_retries=3)
total, n, errored, cursor = 0, 0, 0, None
while True:
    page = c.runs.list(page_size=100, cursor=cursor)
    for r in page.runs or []:
        n += 1
        rec = getattr(r, "received", None)
        total += (getattr(rec, "input_tokens", 0) or 0) if rec else 0
        errored += getattr(r, "status", "") == "errored"
    cursor = getattr(page, "next_cursor", None) or getattr(page, "cursor", None)
    if not cursor or not page.runs:
        break
print({"runs": n, "errored": errored, "billed_input_tokens": total})
