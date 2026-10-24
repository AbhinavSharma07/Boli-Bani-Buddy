import json

import pytest

from bolibani import voice


def line_checks(normal, slow):
    return {"normal": {"words": normal}, "slow": {"words": slow}}


@pytest.fixture
def checks(tmp_path, monkeypatch):
    data = {"sources": {
        "google": {"lines": {
            "1": line_checks([[95, 0.1, 0.5], [85, 0.6, 0.9], [None, 0.0, 0.0]],
                             [[95, 0.1, 0.7], [72, 0.8, 1.2], [None, 0.0, 0.0]]),
            "2": line_checks([[90, 0.1, 0.4], [0, 0.5, 0.8]], [[60, 0.1, 0.4], [91, 0.5, 0.8]]),
        }},
        "mms": {"lines": {
            "2": line_checks([[75, 0.2, 0.5], [88, 0.6, 0.9]], [[50, 0.2, 0.5], [40, 0.6, 0.9]]),
        }},
    }}
    (tmp_path / "test_bani.json").write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(voice, "VOICE_DIR", tmp_path)
    voice._checks.cache_clear()
    yield voice.VoiceChecks()
    voice._checks.cache_clear()


def test_line_needs_every_word_in_one_voice(checks):
    assert checks.line_source("test_bani", 1) == "google"
    assert checks.line_source("test_bani", 1, slow=True) == "google"
    assert checks.line_source("test_bani", 2) == "mms"
    assert checks.line_source("test_bani", 2, slow=True) is None


def test_word_clip_prefers_first_passing_voice(checks):
    assert checks.word_clip("test_bani", 1, 0) == ("google", 0.1, 0.5)
    assert checks.word_clip("test_bani", 1, 1, slow=True) is None
    assert checks.word_clip("test_bani", 2, 0) == ("google", 0.1, 0.4)
    assert checks.word_clip("test_bani", 2, 1) == ("mms", 0.6, 0.9)
    assert checks.word_clip("test_bani", 2, 1, slow=True) == ("google", 0.5, 0.8)


def test_unchecked_and_unknown(checks):
    assert checks.word_clip("test_bani", 1, 2) is None
    assert checks.word_clip("test_bani", 1, 9) is None
    assert checks.line_source("test_bani", 99) is None
    assert checks.line_source("other_bani", 1) is None


def test_reads_single_voice_file(tmp_path, monkeypatch):
    old = {"voice_model": "facebook/mms-tts-pan", "lines": {"5": line_checks([[90, 0.1, 0.4]], [[90, 0.1, 0.5]])}}
    (tmp_path / "old_bani.json").write_text(json.dumps(old), encoding="utf-8")
    monkeypatch.setattr(voice, "VOICE_DIR", tmp_path)
    voice._checks.cache_clear()
    assert voice.VoiceChecks().word_clip("old_bani", 5, 0) == ("mms", 0.1, 0.4)
    voice._checks.cache_clear()
