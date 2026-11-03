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
    yield voice.VoiceChecks(["google", "mms"])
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


def test_giani_then_meta_voice_by_default():
    assert voice.SOURCES == ["giani", "mms", "google"]


def test_giani_recording_is_used_wherever_it_has_the_line(tmp_path, monkeypatch):
    computer = {"sources": {"mms": {"lines": {
        "3": line_checks([[95, 0.1, 0.4], [95, 0.5, 0.9]], []),
        "4": line_checks([[95, 0.1, 0.4]], []),
    }}}}
    giani = {"sources": {"giani": {"voice_model": "Giani Test Singh", "lines": {
        "3": line_checks([[90, 0.2, 0.6], [0, 0.7, 1.1]], [[90, 0.2, 0.6], [0, 0.7, 1.1]]),
    }}}}
    (tmp_path / "voice").mkdir()
    (tmp_path / "voice" / "b.json").write_text(json.dumps(computer), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(giani), encoding="utf-8")
    monkeypatch.setattr(voice, "VOICE_DIR", tmp_path / "voice")
    monkeypatch.setattr(voice, "RECITATION_DIR", tmp_path)
    voice._checks.cache_clear()
    checks = voice.VoiceChecks()
    assert checks.line_source("b", 3) == "giani"
    assert checks.reciter("b", 3) == "Giani Test Singh"
    assert checks.word_clip("b", 3, 1) == ("giani", 0.7, 1.1)
    assert checks.line_source("b", 4) == "mms"
    assert checks.reciter("b", 4) is None
    assert checks.line_timing("b", 3) == [[0.2, 0.6], [0.7, 1.1]]
    assert checks.line_timing("b", 3, slow=True) == [[0.286, 0.857], [1.0, 1.571]]
    assert checks.line_timing("b", 4) == [[0.1, 0.4]]
    assert checks.line_timing("b", 9) is None
    voice._checks.cache_clear()


def test_recorded_voice_slows_down_without_changing_pitch(tmp_path):
    import io

    import numpy as np
    import soundfile as sf

    from bolibani.speech import SLOW_RATE, RecordedVoice, stretch

    sr = 16000
    tone = np.sin(2 * np.pi * 220 * np.arange(sr) / sr).astype(np.float32)
    slow = stretch(tone, SLOW_RATE, sr)
    assert len(slow) == int(sr / SLOW_RATE)
    spectrum = np.abs(np.fft.rfft(slow[2000:-2000]))
    assert np.fft.rfftfreq(len(slow) - 4000, 1 / sr)[spectrum.argmax()] == pytest.approx(220, abs=3)

    recorded = RecordedVoice(tmp_path)
    with pytest.raises(FileNotFoundError):
        recorded.wav("ਸਚ")
    recorded.save("ਸਚ", tone, sr)
    normal, _ = sf.read(io.BytesIO(recorded.wav("ਸਚ")))
    slowed, _ = sf.read(io.BytesIO(recorded.wav("ਸਚ", SLOW_RATE)))
    assert len(slowed) == int(len(normal) / SLOW_RATE)
    word, _ = sf.read(io.BytesIO(recorded.clip("ਸਚ", 0.2, 0.5, SLOW_RATE)))
    assert len(word) > 0.3 * sr / SLOW_RATE
