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
    assert titles[:3] == ["Mangal", "ਜਪੁ", "Pauri 1"]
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
