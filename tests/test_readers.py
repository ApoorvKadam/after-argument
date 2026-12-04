"""The transcript readers' prompts: the five listening questions word for word, and the side question in a prompt of its own."""
import importlib

from app import court


def load(monkeypatch, which):
    monkeypatch.setenv("AA_READER_SET", which)
    import scripts.court_words as w
    return importlib.reload(w)


def test_listening_prompt_asks_the_five_questions_without_the_audio_line(monkeypatch):
    w = load(monkeypatch, "listen")
    assert list(w.SCHEMA["properties"]) == ["delivery", "impatient", "open", "forceful", "clarity"]
    assert "The clip holds only" not in w.system("words_and_timing") and court.LISTENING["questions"]["impatient"]["instructions"] in w.QTEXT
    assert w.SCHEMA["properties"]["clarity"]["required"] == ["almost_none", "some", "most", "all"]
    a = w.norm({"delivery": {"yes": 0.7}, "impatient": {"yes": 0.2}, "open": {"yes": 0.5}, "forceful": {"0": 1, "1": 2, "2": 1},
                "clarity": {"almost_none": 0, "some": 0, "most": 1, "all": 3}})
    assert a["forceful"]["score"] == 1.0 and a["clarity"]["probabilities"]["all"] == 0.75


def test_side_question_has_its_own_prompt(monkeypatch):
    w = load(monkeypatch, "position")
    assert list(w.SCHEMA["properties"]) == ["position"] and court.SIDE["context"] in w.system("words_only")
