"""The three views and a case page render from the shipped data, and the access code gates every page and Upload and ask."""
from fastapi.testclient import TestClient

from app import court, main, meter


def test_views_render(monkeypatch):
    monkeypatch.delenv("AA_LABEL_FILES", raising=False)            # the pages as a fresh copy shows them, with no labels
    c = TestClient(main.app)
    for path, text in [("/", "Argued, not yet decided"), ("/hearings/25-170", "Justices and their exchanges"), ("/ask", "Any audio or video file"),
                       ("/agreement", "What is compared")]:
        r = c.get(path)
        assert r.status_code == 200 and text in r.text, path
        assert "Not a prediction" in r.text or path in ("/ask", "/agreement"), path
    for by in court.METHODS:                                      # every method's view of the queue and a case page
        for path in ("/", "/hearings/25-498"):
            assert c.get(f"{path}?by={by}").status_code == 200, (path, by)


def test_a_copy_without_saved_answers_says_so(monkeypatch):
    """A fresh copy of the repository has no saved answers: the pages say they are not loaded, never that the evidence is thin."""
    monkeypatch.delenv("AA_LABEL_FILES", raising=False)
    monkeypatch.setattr(court, "has_answers", lambda by: False)
    c = TestClient(main.app)
    for path in ("/", "/hearings/25-498"):
        page = c.get(path).text
        assert "Answers not loaded" in page and "not loaded on this copy" in page, path
        assert "Not enough evidence" not in page and "has not been tested" not in page and "judged four ways" not in page, path
    assert "The evaluation data is not loaded on this copy" in c.get("/agreement").text


def test_access_code_gates_everything(monkeypatch):
    monkeypatch.setattr(main, "ACCESS", "open-sesame")
    monkeypatch.setattr(meter, "hume", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Hume called without the code")))
    c = TestClient(main.app)
    some_clip = next((court.DATA / "clips").glob("*.mp3")).name
    for path in ["/", "/hearings/25-170", "/hearings/24-924", "/ask", "/agreement", "/label/1", f"/clips/{some_clip}"]:
        r = c.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/enter", path
    r = c.post("/ask", files={"audio": ("a.mp3", b"ID3" + b"0" * 4000, "audio/mpeg")}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/enter"
    r = TestClient(main.app).get("/", headers={b"cookie": b"aa=\xe9.x"}, follow_redirects=False)
    assert r.status_code == 303                                          # a cookie that is not plain ASCII is turned away, not a 500
    assert c.get("/static/style.css").status_code == 200                 # the stylesheet stays public for the code page
    assert "not right" in c.post("/enter", data={"code": "wrong"}).text
    assert c.post("/enter", data={"code": "open-sesame"}).status_code == 200
    assert "Argued, not yet decided" in c.get("/").text


def test_wrong_codes_are_capped_per_visitor(monkeypatch):
    monkeypatch.setattr(main, "ACCESS", "open-sesame")
    monkeypatch.setattr(main, "_failed", {})
    c = TestClient(main.app)
    for _ in range(20):                                    # no Cloudflare header (a local copy): the connection's address counts
        assert "not right" in c.post("/enter", data={"code": "wrong"}, headers={"x-forwarded-for": "198.51.100.4"}).text
    assert "Too many" in c.post("/enter", data={"code": "open-sesame"}, headers={"x-forwarded-for": "203.0.113.9"}).text   # a forged hop does not help
    guesser, other = {"cf-connecting-ip": "192.0.2.7"}, {"cf-connecting-ip": "203.0.113.9"}
    assert c.post("/enter", data={"code": "open-sesame"}, headers=other).status_code == 200     # behind Cloudflare its header names the visitor
    for _ in range(20):
        c.post("/enter", data={"code": "wrong"}, headers=guesser)
    assert "Too many" in c.post("/enter", data={"code": "open-sesame"}, headers=guesser).text


def test_labeling_forms_refuse_another_site(monkeypatch):
    """A form posted from another site cannot finish or change the labels."""
    def never():
        raise AssertionError("labels finished from another site")
    monkeypatch.setattr(main, "LABELING", True)
    monkeypatch.setattr(court, "finish", never)
    local = TestClient(main.app, base_url="http://127.0.0.1:8062")
    assert local.post("/label/finish", data={"stop": "stop"}, headers={"origin": "https://elsewhere.example"}).status_code == 403
    rebound = TestClient(main.app, base_url="http://elsewhere.example:8062")      # a site whose name now points at 127.0.0.1
    assert rebound.post("/label/finish", data={"stop": "stop"}, headers={"origin": "http://elsewhere.example:8062"}).status_code == 403
    done = []
    monkeypatch.setattr(court, "finish", lambda: done.append(1))
    ok = TestClient(main.app, base_url="http://localhost:8062").post("/label/finish", data={"stop": "stop"}, headers={"origin": "http://localhost:8062"}, follow_redirects=False)
    assert ok.status_code == 303 and done == [1]


def test_enter_refuses_a_large_body_and_a_new_code_signs_everyone_out(monkeypatch):
    monkeypatch.setattr(main, "ACCESS", "first-code")
    monkeypatch.setattr(main, "_failed", {})
    c = TestClient(main.app)
    assert c.post("/enter", data={"code": "x" * 5000}).status_code == 413
    assert "Argued, not yet decided" in c.post("/enter", data={"code": "first-code"}).text
    monkeypatch.setattr(main, "ACCESS", "second-code")
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/enter"


def test_on_render_the_app_will_not_start_without_its_codes():
    import os
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if k not in ("AA_ACCESS_CODE", "AA_SECRET")} | {"RENDER": "true"}
    r = subprocess.run([sys.executable, "-c", "import app.main"], env=env, cwd=court.ROOT, capture_output=True, text=True)
    assert r.returncode != 0 and "AA_ACCESS_CODE and AA_SECRET must both be set" in r.stderr
