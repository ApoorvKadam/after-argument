"""After Argument: review court-dependent investments after oral argument, using evidence from what the justices said and how
they said it, with Hume's Audio Decision API. It ranks positions for an investment review; it does not predict rulings."""
import functools
import hashlib
import hmac
import os
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
from collections import defaultdict, deque
from datetime import datetime
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import court, hume, meter, agreement_court as agreement

app = FastAPI(title="After Argument", docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=court.ROOT / "app/static"), name="static")
app.mount("/clips", StaticFiles(directory=court.DATA / "clips"), name="clips")
app.mount("/samples", StaticFiles(directory=court.DATA / "samples"), name="samples")
if court.TURNS.is_dir():         # cut locally; a copy without them still starts
    app.mount("/turns", StaticFiles(directory=court.TURNS), name="turns")
pages = Jinja2Templates(directory=court.ROOT / "app/templates")
pages.env.filters["clock"] = lambda s: f"{int(float(s) // 60)}:{int(float(s) % 60):02d}"
pages.env.filters["pct"] = lambda p: "" if p is None else f"{round(float(p) * 100)}%"


def _words_date(s):
    """'6/2/2025' or '11/03/25' as 'June 2, 2025'; anything else unchanged."""
    try:
        m, d, y = (int(x) for x in str(s).split("/"))
        return datetime(y + 2000 if y < 100 else y, m, d).strftime("%B %-d, %Y")
    except (ValueError, TypeError):
        return s


pages.env.filters["date"] = _words_date
pages.env.filters["pts"] = lambda g: "" if g is None else f"{g * 100:+.1f} points"   # one decimal: 0.097 must not read as +10
pages.env.filters["gapfmt"] = lambda g, by: "" if g is None else f"{g:+.2f} SD" if by == "pitch" else f"{g * 100:+.1f} points"
pages.env.filters["sentence"] = lambda s: s[:1].upper() + s[1:] + ("" if s.rstrip()[-1:] in ".?!\"”" else ".")   # a question presented reads as a sentence however the petition set it
pages.env.filters["who"] = lambda j: j.replace("CHIEF JUSTICE ", "Chief Justice ").replace("JUSTICE ", "Justice ").title()
pages.env.globals["v"] = int(time.time())
LABELING = os.environ.get("AA_LABELING") == "1"            # the labeling copy runs only on the labeler's machine
ACCESS = os.environ.get("AA_ACCESS_CODE", "")              # reviewer access code; empty means no gate (local copies)
SECRET = (os.environ.get("AA_SECRET") or secrets.token_hex(16)).encode()
ON_RENDER = bool(os.environ.get("RENDER"))                # Render sets RENDER on every service it runs
if ON_RENDER and not (ACCESS and os.environ.get("AA_SECRET")):
    raise SystemExit("AA_ACCESS_CODE and AA_SECRET must both be set on Render; the app does not start without them.")
EXPIRES = datetime.fromisoformat(os.environ.get("AA_KEY_EXPIRES", "2026-12-08T16:33:00-05:00"))
if EXPIRES.tzinfo is None:                                  # a time written without an offset is Eastern
    EXPIRES = EXPIRES.replace(tzinfo=ZoneInfo("America/New_York"))
MAX_UPLOAD = 24_000_000
PER_HOUR = 30                       # live uploads an hour from one network address; reviewers in one office share an address
QUEUE_WAIT = 30                     # seconds an upload waits for the one being processed before it is asked to try again
QUEUE_MAX = 3                       # uploads that may wait at once; more are asked to try again at once, so waiting cannot use up the workers
_line = {"n": 0}                    # uploads waiting for their turn now
DAILY_TOKENS = int(os.environ.get("AA_DAILY_TOKENS", "1000000"))   # more than ten 10-minute uploads (up to about 67,000 tokens each, estimated) a day
_uploads = defaultdict(deque)       # reviewer -> upload times in the last hour, held in memory
_converting = threading.Lock()      # one upload converts at a time on the whole server (512 MB on the free plan)
_day = {}
_lock = threading.Lock()


def locked():
    """Model output stays hidden on the labeling copy until the labeler has finished labeling."""
    return LABELING and not court.finished()


def view(request, name, **ctx):
    return pages.TemplateResponse(request, name, {"labeling": LABELING, "locked": locked(), "methods": court.METHODS, **ctx})


def _sign(v):
    """Signed with the secret and the access code together, so changing the code signs everyone out."""
    return hmac.new(SECRET + ACCESS.encode(), v.encode(), hashlib.sha256).hexdigest()[:24]


def _declared_over(request, limit):
    """True when the body's declared size is over limit or not a number: such a request is refused before its body is read."""
    try:
        return int(request.headers.get("content-length", "")) > limit
    except ValueError:
        return True


@app.middleware("http")
async def reviewer_gate(request: Request, call_next):
    """With an access code set, every page needs the signed cookie the entry form gives; the code is in the submission email."""
    p = request.url.path
    if p == "/enter" and request.method == "POST" and _declared_over(request, 4096):
        r = view(request, "enter.html", error="That request is too large.")
        r.status_code = 413
        return r
    if ACCESS and not (p.startswith("/static") or p == "/enter"):
        rid = request.cookies.get("aa", "")
        if not rid or "." not in rid or not hmac.compare_digest(_sign(rid.split(".")[0]).encode(), rid.split(".")[1].encode()):
            return RedirectResponse("/enter", status_code=303)
    if p == "/ask" and request.method == "POST" and _declared_over(request, MAX_UPLOAD + 100_000):
        return _ask_view(request, "That file is over 24 MB.", status_code=413)    # refused before the form is read and stored
    return await call_next(request)


@app.get("/enter", response_class=HTMLResponse)
def enter_page(request: Request):
    return view(request, "enter.html", error=None)


_failed = {}      # visitor -> times of wrong codes in the last hour, in memory and per address: a restart forgets them


def _visitor(request):
    """The visitor's address: CF-Connecting-IP, which Cloudflare in front of onrender.com sets and a client cannot forge, else the
    connection's (local copies). Not X-Forwarded-For: Render appends to it, so its last hop is Render's own proxy."""
    return request.headers.get("cf-connecting-ip", "").strip() or (request.client.host if request.client else "")


@app.post("/enter", response_class=HTMLResponse)
def enter(request: Request, code: str = Form("")):
    who, now = _visitor(request), time.time()
    with _lock:
        for k in [k for k, v in _failed.items() if not v or now - v[-1] >= 3600]:
            del _failed[k]                  # forget addresses with no wrong code in the last hour
        tries = _failed[who] = [t for t in _failed.get(who, []) if now - t < 3600]
        if len(tries) >= 20:
            return view(request, "enter.html", error="Too many wrong codes from this address. Try again in an hour.")
        tries.append(now)                   # counted before the check, so guesses sent at once cannot pass the cap
    if not ACCESS or not hmac.compare_digest(code.strip().encode(), ACCESS.encode()):
        print("access: wrong code; address from",     # where the address came from, never the address or the code
              "the Cloudflare header" if request.headers.get("cf-connecting-ip", "").strip() else "the connection", flush=True)
        return view(request, "enter.html", error="That access code is not right.")
    with _lock:
        tries.remove(now)                   # the right code is not a wrong try
    rid = secrets.token_hex(8)
    r = RedirectResponse("/", status_code=303)
    r.set_cookie("aa", f"{rid}.{_sign(rid)}", httponly=True, samesite="lax", secure=ON_RENDER or request.url.scheme == "https",
                 max_age=30 * 86400)          # behind Render's proxy the scheme reads http, so Render alone sets Secure
    return r


@app.get("/", response_class=HTMLResponse)
def decision_queue(request: Request, by: str = "hume"):
    if locked():
        return RedirectResponse("/label", status_code=303)
    by = by if by in court.METHODS else "hume"
    hc = court.hero()
    hero = None
    if hc:
        hero = {**hc, "wave": hume.wave(court.DATA / "clips" / f"{hc['clip']}.mp3"), "hearing": court.hearings()[hc["docket"]],
                "answers": {a: court.skeptical(court.answers(a, hc["clip"])) for a in ("words_only", "words_and_timing", "hume")},
                "pitch": (court._load("pitch").get(hc["clip"]) or {}).get("z")}
    pending = court.queue(by, "pending")
    for r in pending:
        r["changed"] = court.changed_by_listening(r["docket"])
        r["coverage"] = court.coverage_gap(r["docket"])
    scored = [r for r in court.queue("hume", "pending") if r["gap"] is not None]
    chance = [{"name": _short(r["hearing"]["name"]), **c} for r in scored if (c := court.rearranged(r["docket"]))]
    rep = agreement.report()
    return view(request, "queue.html", by=by, pending=pending, decided=court.queue(by, "decided"), hero=hero,
                ran=court.has_answers(by), t={"priority": court.PRIORITY, "listen": court.LISTEN},
                chance=chance, views=_views(), tested=rep if rep["clips"] and rep["found"]["of"] and {"hume", court.BASE} <= set(rep["methods_run"]) else None)


def _short(name):
    """A case's short name for a sentence: the first word of the first party."""
    return name.split(" v. ")[0].split()[0]


def _views():
    """What switching the judged-by view changes for the pending cases: whether their order moves, and each case whose action
    differs between Hume and the two transcript readers (pitch sets no action)."""
    if not all(court.has_answers(a) for a in court.METHODS):
        return None                                    # a copy without the saved answers has nothing to compare
    rows = {a: court.queue(a, "pending") for a in court.METHODS}
    differ = []
    for r in rows["hume"]:
        acts = {a: next(x["category"] for x in rows[a] if x["docket"] == r["docket"]) for a in court.METHODS if a != "pitch"}
        if len(set(acts.values())) > 1:
            differ.append({"name": _short(r["hearing"]["name"]), **acts})
    return {"same_order": len({tuple(r["docket"] for r in q) for q in rows.values()}) == 1, "differ": differ}


@app.get("/hearings/{docket}", response_class=HTMLResponse)
def hearing_page(request: Request, docket: str, by: str = "hume"):
    if locked():
        return RedirectResponse("/label", status_code=303)
    h = court.hearings().get(docket) or _missing()
    by = by if by in court.METHODS else "hume"
    clips = sorted((c for c in court.manifest().values() if c["docket"] == docket and c["role"] == "eval"), key=lambda c: c["start"])
    rows = {c["clip"]: {**c, "sk": {a: court.skeptical(court.answers(a, c["clip"])) for a in court.METHODS if a != "pitch"},
                        "pitch": (court._load("pitch").get(c["clip"]) or {}).get("z")} for c in clips}
    result = court.evaluate(docket, by)
    bench = []
    for j in result["justices"]:
        pet = [rows[c] for _, c in j["exchanges"]["petitioner"]]
        res = [rows[c] for _, c in j["exchanges"]["respondent"]]
        reason = None if j["eligible"] else f"{j['fund']} to the petitioner's side and {j['other']} to the respondent's: 3 each needed"
        bench.append({**j, "pet": pet, "res": res, "reason": reason})
    return view(request, "hearing.html", h=h, docket=docket, by=by, result=result, bench=bench, rows=rows, ran=court.has_answers(by),
                changed=court.changed_by_listening(docket),
                words=court.evaluate(docket, court.BASE), others={a: court.evaluate(docket, a) for a in court.METHODS},
                coverage=court.coverage_gap(docket),
                others_spoke=len({c["justice"] for c in court.manifest().values() if c["docket"] == docket} - {j["justice"] for j in bench}))


@app.get("/agreement", response_class=HTMLResponse)
def agreement_page(request: Request):
    if locked():
        return RedirectResponse("/label", status_code=303)
    return view(request, "agreement.html", report=agreement.report(), questions=court.QUESTIONS)


# Upload and ask --------------------------------------------------------------------------------------------------------
def _reviewer(request):
    """Who the hourly limit counts: the visitor's address, which a new cookie does not change."""
    return _visitor(request) or "anon"


def _samples():
    """The justice turns in data/court/samples, exactly as Hume heard them, for a reviewer to download and upload; they return
    their saved answers even after the key expires. From a hearing outside my labels."""
    return [court.manifest()[p.stem] for p in sorted((court.DATA / "samples").glob("*.wav"))]


@functools.lru_cache(maxsize=1)
def _sample_keys():
    """The cache keys of the sample turns: the only uploads whose saved answer is called the evaluation's."""
    return {meter.key("hume-audio-decisions", court.LISTENING, digest=meter.file_sha(p)) for p in (court.DATA / "samples").glob("*.wav")}


def _samples_saved():
    """True when the sample turns' saved answers are here: on the deployed app, not on a copy of the public repository."""
    return all(meter.cached("hume", k) for k in _sample_keys())


@app.get("/ask", response_class=HTMLResponse)
def ask_page(request: Request):
    return _ask_view(request)


def _ask_view(request, error=None, result=None, saved="", filename=None, status_code=200):
    now = datetime.now(ZoneInfo("America/New_York"))
    r = view(request, "ask.html", result=result, error=error, saved=saved, filename=filename, live=now < EXPIRES and hume.available(),
             expires=EXPIRES, expired=now >= EXPIRES, questions=court.LISTENING["questions"], context=court.LISTENING["context"],
             court=court, samples=_samples(), samples_saved=_samples_saved(), per_hour=PER_HOUR)
    r.status_code = status_code
    return r


@app.post("/ask", response_class=HTMLResponse)
def ask(request: Request, audio: UploadFile = File(...)):          # plain def: runs in the threadpool
    live = datetime.now(ZoneInfo("America/New_York")) < EXPIRES and hume.available()

    def again(error, result=None, saved=""):
        return _ask_view(request, error, result, saved, audio.filename)
    up = audio.file                     # spooled to disk by the form parser; hashed and copied 1 MB at a time, never held whole
    up.seek(0, os.SEEK_END)
    if up.tell() > MAX_UPLOAD:
        return again("That file is over 24 MB.")
    up.seek(0)
    whole = meter.key("hume-audio-decisions", court.LISTENING, digest=meter.file_sha(up))
    hit = meter.cached("hume", whole)
    if hit:                             # a recording already answered: the saved answer, said so on the page
        return again(None, result={"parts": [{"start_s": 0.0, **hit}]}, saved="evaluation" if whole in _sample_keys() else "saved")
    hit = meter.cached("upload", whole)
    if hit:                             # a long recording already answered part by part
        return again(None, result=hit, saved="saved")
    who = _reviewer(request)
    now = time.time()
    with _lock:                         # the hourly limit is checked before any conversion runs
        q = _uploads[who]
        while q and now - q[0] > 3600:
            q.popleft()
        over_hour = f"This network address has sent {PER_HOUR} live uploads in the last hour; try again a little later."
        if len(q) >= PER_HOUR:
            return again(over_hour)
        waits = _line["n"] < QUEUE_MAX
        _line["n"] += waits
    try:                                # a second upload waits its turn, outside the lock, instead of being refused at once
        turn = waits and _converting.acquire(timeout=QUEUE_WAIT)
    finally:
        with _lock:
            _line["n"] -= waits
    if not turn:
        return again("One upload at a time; another is being processed. Try again in a minute.")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "upload")
            up.seek(0)
            with open(src, "wb") as fh:
                shutil.copyfileobj(up, fh, 1 << 20)
            try:                            # any audio or video file: checked, converted, measured, cut at pauses past 5 minutes
                wav, secs, spans = hume.prepare(src, tmp)
            except Exception:
                return again("That file is not an audio or video recording this page can read.")
            if secs < 1.0:
                return again("The recording is shorter than one second.")
            if secs > hume.MAX_UPLOAD_S:
                return again("Uploads are limited to 10 minutes.")
            if not live:
                if datetime.now(ZoneInfo("America/New_York")) >= EXPIRES:
                    return again(f"Live listening ended when the evaluation key expired ({EXPIRES:%b %d, %Y, %I:%M %p} ET)."
                                 + (" Every saved result in the app still works, and recordings from the evaluation return their saved answers."
                                    if _samples_saved() else ""))
                return again("Live listening is off on this copy."
                             + (" Recordings from the evaluation still return their saved answers." if _samples_saved() else ""))
            try:                            # one file per part; a single part is sent as uploaded, so its cache key is the file
                if hume.silent(wav):
                    return again("This recording is silent or nearly silent, so there is nothing to listen to.")
                clips = [src]
                if len(spans) > 1:
                    clips = [os.path.join(tmp, f"part{i}.wav") for i in range(len(spans))]
                    for clip, (a, b) in zip(clips, spans):
                        hume.to_wav(wav, clip, a, b)
                loud = [True] if len(spans) == 1 else [not hume.silent(c) for c in clips]   # a silent part is not sent
            except subprocess.SubprocessError:
                return again("Checking this recording failed or took too long; try a shorter file.")
            ests = [hume.estimate(b - a, court.LISTENING) if ok else 0 for (a, b), ok in zip(spans, loud)]   # network calls, outside the lock
            with _lock:
                if len(q) >= PER_HOUR:      # counted again: an upload from the same address may have gone through while this one waited
                    return again(over_hour)
                day = time.strftime("%Y-%m-%d")
                if _day.get(day, 0) + sum(ests) > DAILY_TOKENS:
                    return again("Today's live listening budget is used up; saved results still work.")
                _day[day] = _day.get(day, 0) + sum(ests)
                q.append(now)

            def refund(start):              # parts from start on were never listened to: their tokens come back, and the hour's slot if none was
                with _lock:
                    _day[day] -= sum(ests[start:])
                    if not start and now in q:
                        q.remove(now)
            parts = []
            try:
                for clip, (a, b), est, ok in zip(clips, spans, ests, loud):
                    if not ok:
                        parts.append({"start_s": round(a, 2), "end_s": round(b, 2), "silent": True})
                        continue
                    saved = meter.cached("hume", meter.key("hume-audio-decisions", court.LISTENING, digest=meter.file_sha(clip)))
                    out = saved or meter.hume(clip, court.LISTENING, est)
                    with _lock:             # the day's count settles to the tokens Hume billed; a saved part bills nothing
                        _day[day] += (0 if saved else out.get("input_tokens") or est) - est
                    parts.append({"start_s": round(a, 2), "end_s": round(b, 2), **out})
                result = {"seconds": round(secs, 2), "parts": parts}
                if len(parts) > 1:          # a re-upload of the same long file returns before conversion, the limits and the budget
                    meter._store("upload", whole, result)
            except meter.CapReached:
                refund(len(parts))
                return again("The project's listening budget is used up; saved results still work.")
            except Exception as e:          # shown plainly; a part Hume may have listened to keeps its tokens and the hour's slot
                unsent = meter.refused_before_listening(e) or isinstance(e, subprocess.SubprocessError)
                refund(len(parts) + (0 if unsent else 1))
                return again(hume.plain_error(e))
    finally:
        _converting.release()
    return again(None, result=result)


# my labels -------------------------------------------------------------------------------------------------------------------------
def _unit(n):
    plan = court.label_plan()
    if not LABELING or not 1 <= n <= len(plan):
        _missing()
    return plan, plan[n - 1]


@app.get("/label", response_class=HTMLResponse)
def label_start():
    if not LABELING:
        _missing()
    done = court.labels()["clips"]
    plan = court.label_plan()
    nxt = next((i for i, u in enumerate(plan) if u["clip"] not in done), None)
    return RedirectResponse(f"/label/{nxt + 1}" if nxt is not None else "/label/done", status_code=303)


@app.get("/label/done", response_class=HTMLResponse)
def label_done(request: Request):
    if not LABELING:
        _missing()
    return view(request, "label_done.html", plan=court.label_plan(), labels=court.labels(), manifest=court.manifest(),
                hearings=court.hearings())


def _todo():
    lab, plan = court.labels(), court.label_plan()
    return (sum(u["kind"] != "practice" and u["clip"] not in lab["clips"] for u in plan)      # every scored entry, whatever its kind
            + sum(1 for s in {u["set"] for u in plan if u.get("set")} if s not in lab["sets"])
            + sum(1 for p in {u["position"] for u in plan if u.get("position")} if p not in lab["positions"]))


def _same_site(request):
    """Labeling forms change saved labels: refuse one posted from another site (a missing Origin and Referer passes), and any
    request not addressed to this machine by name, so a site that points its own name at 127.0.0.1 cannot pass as the same site."""
    if request.url.hostname not in ("127.0.0.1", "localhost"):
        raise HTTPException(403, "This form must be sent from the labeling page.")
    src = request.headers.get("origin") or request.headers.get("referer") or ""
    if src and urlparse(src).netloc != request.url.netloc:
        raise HTTPException(403, "This form must be sent from the labeling page.")


@app.post("/label/finish")
async def label_finish(request: Request):
    if not LABELING:
        _missing()
    _same_site(request)
    stop = str((await request.form()).get("stop", "")).strip().lower()
    if _todo() and stop != "stop":       # before every scored answer is saved, only a typed "stop" ends labeling
        return RedirectResponse("/label/done", status_code=303)
    court.finish()
    return RedirectResponse("/agreement", status_code=303)


@app.get("/label/{n}", response_class=HTMLResponse)
def label_page(request: Request, n: int):
    plan, u = _unit(n)
    c = court.manifest()[u["clip"]]
    lab = court.labels()
    h = court.hearings()[c["docket"]]
    first_of_position = u.get("position") and (n == 1 or plan[n - 2].get("position") != u["position"])
    qs, t = court.label_questions(), court.turn(u["clip"])
    return view(request, "label.html", n=n, total=len(plan), u=u, c=c, h=h, court=court,
                questions={q: s for q, s in qs.items() if not (t and q == "position")}, side_q=qs.get("position") if t else None,
                turn=t and {**t, "wave": hume.wave(t["path"])},
                saved=lab["clips"].get(u["clip"]), set_saved=lab["sets"].get(u.get("set")), pos_saved=lab["positions"].get(u.get("position")),
                first=n == 1, first_of_position=first_of_position, choices=court.SET_CHOICES,
                wave=hume.wave(court.DATA / "clips" / f"{u['clip']}.mp3"),
                parts=[{"n": i + 1, "kind": x["kind"], "done": x["clip"] in lab["clips"]} for i, x in enumerate(plan)],
                done_count=sum(x["clip"] in lab["clips"] for x in plan))


@app.post("/label/{n}")
async def label_save(request: Request, n: int):
    plan, u = _unit(n)
    _same_site(request)
    if court.finished():
        raise HTTPException(409, "Labeling is finished; the labels are kept as they were.")
    form = await request.form()
    qs = court.label_questions()
    row = {q: form.get(q, "") for q in qs}
    allowed = {q: set(court.options(q, s)) for q, s in qs.items()}
    if any(row[q] not in allowed[q] for q in row):
        raise HTTPException(400, "Answer every question before saving.")
    row["note"] = form.get("note", "")
    row["cant_hear"] = "yes" if form.get("cant_hear") == "yes" else ""
    if u.get("last_of_set") and form.get("set_choice") not in court.SET_CHOICES:
        raise HTTPException(400, "Answer the question about this set before saving.")
    if u.get("last_of_position") and form.get("position_choice") not in court.SET_CHOICES:
        raise HTTPException(400, "Answer the question about this case before saving.")
    court.save_clip_label(u["clip"], row)
    if u.get("last_of_set"):
        court.save_decision("sets", u["set"], form["set_choice"], form.get("set_note", ""))
    if u.get("last_of_position"):
        court.save_decision("positions", u["position"], form["position_choice"], form.get("position_note", ""))
    return RedirectResponse(f"/label/{n + 1}" if n < len(plan) else "/label/done", status_code=303)


def _missing():
    raise HTTPException(404)
