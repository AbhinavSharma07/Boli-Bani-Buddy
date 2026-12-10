import io

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from bolibani.align import AlignmentError
from bolibani.scoring import LineResult, WordResult
from bolibani.server import create_app


class FakeScorer:
    def __init__(self):
        self.calls = []

    def score(self, samples, line):
        self.calls.append((len(samples), line.id))
        if len(samples) < 16000:
            raise AlignmentError("too short")
        words = [WordResult(i, w.text, w.spoken, 90, "correct", i * 0.5, i * 0.5 + 0.4, w.spoken)
                 for i, w in enumerate(line.words)]
        return LineResult(90, words, " ".join(w.spoken for w in line.words), len(samples) / 16000)


class FakeSpeaker:
    def __init__(self):
        self.calls = []

    def wav(self, text, rate):
        self.calls.append((text, rate))
        return b"RIFF-fake"

    def clip(self, text, start, end, rate):
        self.calls.append((text, start, end, rate))
        return b"RIFF-clip"


def wav(seconds, rate=48000):
    buf = io.BytesIO()
    sf.write(buf, np.random.default_rng(0).normal(0, 0.1, int(seconds * rate)).astype(np.float32), rate, format="WAV")
    return buf.getvalue()


@pytest.fixture
def scorer():
    return FakeScorer()


@pytest.fixture
def speaker():
    return FakeSpeaker()


@pytest.fixture
def google():
    return FakeSpeaker()


class AllVoice:
    def line_source(self, slug, line_id, slow=False):
        return "google"

    def word_clip(self, slug, line_id, index, slow=False):
        return ("mms" if index == 1 else "google", 0.5 * index, 0.5 * index + 0.4)

    def reciter(self, slug, line_id):
        return None

    def line_timing(self, slug, line_id, slow=False):
        return None


class VoiceWithoutAad(AllVoice):
    def line_source(self, slug, line_id, slow=False):
        return None if line_id == 14 else "google"

    def word_clip(self, slug, line_id, index, slow=False):
        return None if (line_id, index) == (14, 0) else super().word_clip(slug, line_id, index, slow)


@pytest.fixture
def client(scorer, speaker, google, tmp_path):
    return TestClient(create_app(scorer_factory=lambda: scorer, voices={"google": lambda: google, "mms": lambda: speaker},
                                 save_dir=tmp_path / "rec", voice=AllVoice()))


def post(client, audio, line=14, bani="japji_sahib"):
    return client.post("/api/score", data={"bani": bani, "line": line}, files={"audio": ("r.wav", audio, "audio/wav")})


def test_banis(client):
    assert client.get("/api/banis").json()[0]["slug"] == "japji_sahib"


def test_bani_sections(client):
    body = client.get("/api/banis/japji_sahib").json()
    titles = [s["title"] for s in body["sections"]]
    assert titles[:3] == ["Mool Mantar", "ਜਪੁ", "Pauri 1"]
    assert titles[-2:] == ["Pauri 38", "ਸਲੋਕੁ"]
    assert len(titles) == 41
    word = body["sections"][1]["lines"][1]["words"][0]
    assert word == {"text": "ਆਦਿ", "spoken": "ਆਦ", "rules": ["silent_sihari"], "note": None, "roman": "aadh",
                    "voice": [True, True]}


def test_unknown_bani(client):
    assert client.get("/api/banis/nope").status_code == 404


def test_rules(client):
    assert "silent_aunkar" in client.get("/api/rules").json()


def test_score_loads_model_lazily_and_resamples(client, scorer, tmp_path):
    assert client.get("/api/status").json()["model_loaded"] is False
    res = post(client, wav(2))
    assert res.status_code == 200
    body = res.json()
    assert body["line"] == 14 and body["score"] == 90
    assert [w["spoken"] for w in body["words"]] == ["ਆਦ", "ਸਚ", "ਜੁਗਾਦ", "ਸਚ"]
    assert scorer.calls == [(32000, 14)]
    assert client.get("/api/status").json()["model_loaded"] is True
    saved = sorted(p.suffix for p in (tmp_path / "rec").iterdir())
    assert saved == [".json", ".wav"]


def test_preload(scorer, speaker, google):
    client = TestClient(create_app(scorer_factory=lambda: scorer, voices={"google": lambda: google, "mms": lambda: speaker},
                                   preload=True))
    status = client.get("/api/status").json()
    assert status["model_loaded"] is True and sorted(status["voices_loaded"]) == ["google", "mms"]


def test_speak_line_uses_spoken_forms(client, speaker, google):
    res = client.get("/api/speak", params={"bani": "japji_sahib", "line": 14})
    assert res.status_code == 200
    assert res.headers["content-type"] == "audio/wav"
    assert google.calls == [("ਆਦ ਸਚ ਜੁਗਾਦ ਸਚ", 1.0)]
    assert speaker.calls == []


def test_speak_word_uses_the_voice_that_passed(client, speaker, google):
    client.get("/api/speak", params={"bani": "japji_sahib", "line": 14, "word": 1})
    client.get("/api/speak", params={"bani": "japji_sahib", "line": 14, "word": 2})
    assert speaker.calls == [("ਆਦ ਸਚ ਜੁਗਾਦ ਸਚ", 0.5, 0.9, 1.0)]
    assert google.calls == [("ਆਦ ਸਚ ਜੁਗਾਦ ਸਚ", 1.0, 1.4, 1.0)]


def test_speak_phrase_from_one_voice(client, google):
    assert client.get("/api/speak", params={"bani": "japji_sahib", "line": 14, "word": 2, "to": 3}).status_code == 200
    assert google.calls == [("ਆਦ ਸਚ ਜੁਗਾਦ ਸਚ", 1.0, 1.9, 1.0)]
    assert client.get("/api/speak", params={"bani": "japji_sahib", "line": 14, "word": 0, "to": 1}).status_code == 404
    assert client.get("/api/speak", params={"bani": "japji_sahib", "line": 14, "word": 3, "to": 2}).status_code == 404
    assert client.get("/api/speak", params={"bani": "japji_sahib", "line": 14, "to": 2}).status_code == 404


def test_speak_word_slow(client, google):
    client.get("/api/speak", params={"bani": "japji_sahib", "line": 12, "word": 0, "slow": True})
    line12 = "ਇਕ ਓਅੰਕਾਰ ਸਤ ਨਾਮ ਕਰਤਾ ਪੁਰਖ ਨਿਰਭਉ ਨਿਰਵੈਰ ਅਕਾਲ ਮੂਰਤ ਅਜੂਨੀ ਸੈਭੰ ਗੁਰ ਪ੍ਰਸਾਦ"
    assert google.calls == [(line12, 0.0, 0.4, 0.7)]


def test_unreliable_voice_is_refused_and_flagged(scorer, speaker, google):
    client = TestClient(create_app(scorer_factory=lambda: scorer, voices={"google": lambda: google, "mms": lambda: speaker},
                                   voice=VoiceWithoutAad()))
    assert client.get("/api/speak", params={"bani": "japji_sahib", "line": 14, "word": 0}).status_code == 404
    assert client.get("/api/speak", params={"bani": "japji_sahib", "line": 14}).status_code == 404
    assert client.get("/api/speak", params={"bani": "japji_sahib", "line": 14, "word": 1}).status_code == 200
    assert speaker.calls == [("ਆਦ ਸਚ ਜੁਗਾਦ ਸਚ", 0.5, 0.9, 1.0)]
    line = client.get("/api/banis/japji_sahib").json()["sections"][1]["lines"][1]
    assert line["voice"] == [False, False]
    assert [w["voice"][0] for w in line["words"]] == [False, True, True, True]


@pytest.mark.parametrize("params", [{"line": 999999}, {"line": 14, "word": 9}, {"line": 14, "word": -1}])
def test_speak_unknown(client, params):
    assert client.get("/api/speak", params={"bani": "japji_sahib", **params}).status_code == 404


def test_too_short(client):
    assert post(client, wav(0.1)).status_code == 422


def test_too_short_for_line(client):
    assert post(client, wav(0.5)).status_code == 422


def test_bad_audio(client):
    assert post(client, b"not audio").status_code == 400


def test_unknown_line(client):
    assert post(client, wav(2), line=999999).status_code == 404


def test_serves_web_app(client):
    res = client.get("/")
    assert res.status_code == 200
    assert "Boli-Bani-Buddy" in res.text


def test_traditions(client):
    t = client.get("/api/traditions").json()
    assert t["default"] == "sgpc" and set(t["traditions"]) == {"sgpc", "taksal", "buddhadal"}
    taksal = client.get("/api/banis/japji_sahib", params={"tradition": "taksal"}).json()
    assert taksal["tradition"] == "taksal" and taksal["has_versions"] is False
    assert client.get("/api/banis/japji_sahib", params={"tradition": "nope"}).status_code == 404


def test_students(client):
    a = client.post("/api/students", json={"name": "Simran"}).json()
    assert client.post("/api/students", json={"name": "simran"}).json() == a
    assert client.post("/api/students", json={"name": "  "}).status_code == 422
    assert client.get("/api/students").json() == [a]


def test_rename_and_remove_student(client):
    a = client.post("/api/students", json={"name": "Diksha"}).json()["id"]
    client.post("/api/students", json={"name": "Arjan"})
    assert client.patch(f"/api/students/{a}", json={"name": "Diksha Kaur"}).json() == {"id": a, "name": "Diksha Kaur"}
    assert client.patch(f"/api/students/{a}", json={"name": "arjan"}).status_code == 422
    assert client.patch("/api/students/999", json={"name": "X"}).status_code == 404
    assert client.delete(f"/api/students/{a}").status_code == 200
    assert [s["name"] for s in client.get("/api/students").json()] == ["Arjan"]
    assert client.delete(f"/api/students/{a}").status_code == 404


def test_score_records_progress(client):
    s = client.post("/api/students", json={"name": "Arjan"}).json()["id"]
    res = client.post("/api/score", data={"bani": "japji_sahib", "line": 14, "student": s},
                      files={"audio": ("r.wav", wav(2), "audio/wav")}).json()
    assert res["progress"]["best"] == {"14": 90}
    assert res["progress"]["today_lines"] == 1 and res["progress"]["streak"] == 1
    summary = client.get(f"/api/students/{s}/progress", params={"bani": "japji_sahib"}).json()
    assert summary["best"] == {"14": 90}


def test_score_phrase_checks_only_its_words_and_is_not_saved(client):
    s = client.post("/api/students", json={"name": "Phrase"}).json()["id"]
    res = client.post("/api/score", data={"bani": "japji_sahib", "line": 14, "student": s, "first": 1, "last": 2},
                      files={"audio": ("r.wav", wav(2), "audio/wav")}).json()
    assert [w["spoken"] for w in res["words"]] == ["ਸਚ", "ਜੁਗਾਦ"]
    assert res["first"] == 1 and "progress" not in res
    assert client.get(f"/api/students/{s}/progress").json()["attempts"] == 0
    bad = client.post("/api/score", data={"bani": "japji_sahib", "line": 14, "first": 2, "last": 9},
                      files={"audio": ("r.wav", wav(2), "audio/wav")})
    assert bad.status_code == 422


def test_score_without_student_records_nothing(client):
    res = post(client, wav(2)).json()
    assert "progress" not in res


def test_unknown_student(client):
    assert client.post("/api/score", data={"bani": "japji_sahib", "line": 14, "student": 999},
                       files={"audio": ("r.wav", wav(2), "audio/wav")}).status_code == 404
    assert client.get("/api/students/999/progress").status_code == 404


@pytest.mark.parametrize("path", ["/", "/style.css", "/app.js"])
def test_web_files_are_always_revalidated(client, path):
    res = client.get(path)
    assert res.status_code == 200
    assert res.headers["cache-control"] == "no-cache"


def test_index_links_versioned_assets(client):
    html = client.get("/").text
    assert 'href="style.css?v=' in html and 'src="app.js?v=' in html
    assert client.get("/index.html").text == html


def test_only_japji_is_offered(client):
    assert [b["slug"] for b in client.get("/api/banis").json()] == ["japji_sahib"]
    assert client.get("/api/banis/sohila_sahib").status_code == 404


def test_upload_too_large(client):
    assert post(client, b"0" * (11 * 1024 * 1024)).status_code == 413


def test_strange_sample_rate_is_refused_before_decoding(client):
    buf = io.BytesIO()
    sf.write(buf, np.zeros(1000, dtype=np.float32), 1000, format="WAV")
    assert post(client, buf.getvalue()).status_code == 400


def test_invalid_samples_are_refused(client):
    buf = io.BytesIO()
    a = np.zeros(48000 * 2, dtype=np.float32)
    a[100] = np.nan
    sf.write(buf, a, 48000, format="WAV", subtype="FLOAT")
    assert post(client, buf.getvalue()).status_code == 400


def test_too_long_is_refused_from_the_header(client):
    assert post(client, wav(61, rate=8000)).status_code == 422


def test_long_name_is_refused(client):
    res = client.post("/api/students", json={"name": "A" * 41})
    assert res.status_code == 422 and "40 characters" in res.json()["detail"]


def test_timezone_is_validated(client):
    s = client.post("/api/students", json={"name": "Tz"}).json()["id"]
    assert client.get(f"/api/students/{s}/progress", params={"tz": 330}).status_code == 200
    assert client.get(f"/api/students/{s}/progress", params={"tz": 5000}).status_code == 422


def test_private_mode_lists_only_requested_students(scorer, speaker, google):
    client = TestClient(create_app(scorer_factory=lambda: scorer, voices={"google": lambda: google, "mms": lambda: speaker},
                                   voice=AllVoice(), private_students=True))
    a = client.post("/api/students", json={"name": "A"}).json()["id"]
    client.post("/api/students", json={"name": "B"})
    assert client.get("/api/students").json() == []
    assert [s["name"] for s in client.get("/api/students", params={"ids": f"{a}"}).json()] == ["A"]


def test_shared_mode_lists_everyone(client):
    client.post("/api/students", json={"name": "A"})
    client.post("/api/students", json={"name": "B"})
    assert [s["name"] for s in client.get("/api/students", params={"ids": ""}).json()] == ["A", "B"]
