import pytest

from bolibani import pronounce_line, pronounce_word
from bolibani.gurmukhi import akhar_count, tokenize


@pytest.mark.parametrize("word, spoken, rule", [
    ("ਨਾਮੁ", "ਨਾਮ", "silent_aunkar"),
    ("ਪੁਰਖੁ", "ਪੁਰਖ", "silent_aunkar"),
    ("ਪ੍ਰਭੁ", "ਪ੍ਰਭ", "silent_aunkar"),
    ("ਸਤਿ", "ਸਤ", "silent_sihari"),
    ("ਹੁਕਮਿ", "ਹੁਕਮ", "silent_sihari"),
    ("ਪ੍ਰਸਾਦਿ", "ਪ੍ਰਸਾਦ", "silent_sihari"),
    ("ਰਾਹੁ", "ਰਾਹੁ", "spoken_aunkar_haha"),
    ("ਕਰਹਿ", "ਕਰਹਿ", "spoken_sihari_haha"),
    ("ਪਾਹਿ", "ਪਾਹਿ", "spoken_sihari_haha"),
    ("ਹੋਹਿ", "ਹੋਹ", "silent_sihari_haha"),
    ("ਦੇਹਿ", "ਦੇਹ", "silent_sihari_haha"),
    ("ਸੁ", "ਸੁ", "short_word"),
    ("ਕਿ", "ਕਿ", "short_word"),
    ("ਭਿ", "ਭਿ", "short_word"),
    ("ੴ", "ਇਕ ਓਅੰਕਾਰ", "exception"),
    ("ਓਹੁ", "ਓਹ", "silent_aunkar_haha"),
    ("ਮੋਹੁ", "ਮੋਹ", "silent_aunkar_haha"),
    ("ਜਪਿਹੁ", "ਜਪਿਹ", "silent_aunkar_haha"),
    ("ਜੀਅਹੁ", "ਜੀਅਹੁ", "spoken_aunkar_haha"),
    ("ਗ੍ਰਿਹੁ", "ਗ੍ਰਿਹੁ", "exception"),
])
def test_rules(word, spoken, rule):
    w = pronounce_word(word)
    assert w.spoken == spoken
    assert rule in w.rules


@pytest.mark.parametrize("word", ["ਨਿਰਭਉ", "ਗੁਰ", "ਅਜੂਨੀ", "ਸੈਭੰ", "ਨਾਨਕ", "ਭਾਉ"])
def test_unchanged(word):
    w = pronounce_word(word)
    assert w.spoken == word
    assert w.rules == ()


def test_inner_matras_untouched():
    assert pronounce_word("ਨਿਰਵੈਰੁ").spoken == "ਨਿਰਵੈਰ"
    assert pronounce_word("ਮੂਰਤਿ").spoken == "ਮੂਰਤ"


def test_tokenize_strips_line_markers():
    assert tokenize("ਹੈ ਭੀ ਸਚੁ ਨਾਨਕ ਹੋਸੀ ਭੀ ਸਚੁ ॥੧॥") == ["ਹੈ", "ਭੀ", "ਸਚੁ", "ਨਾਨਕ", "ਹੋਸੀ", "ਭੀ", "ਸਚੁ"]
    assert tokenize("॥ ਜਪੁ ॥") == ["ਜਪੁ"]


def test_akhar_count_ignores_pairin():
    assert akhar_count("ਪ੍ਰਭੁ") == 2
    assert akhar_count("ਸੁ") == 1


def test_mahala_ordinal():
    words = pronounce_line("ਗਉੜੀ ਮਹਲਾ ੫ ॥")
    assert [w.spoken for w in words] == ["ਗਉੜੀ", "ਮਹਲਾ", "ਪੰਜਵਾਂ"]
    assert "mahala" in words[-1].rules


def test_mahala_short_and_patshahi():
    assert [w.spoken for w in pronounce_line("ਸਲੋਕ ਮਃ ੫ ॥")] == ["ਸਲੋਕ", "ਮਹਲਾ", "ਪੰਜਵਾਂ"]
    assert [w.spoken for w in pronounce_line("ਸ੍ਰੀ ਮੁਖਵਾਕ ਪਾਤਿਸਾਹੀ ੧੦ ॥")][-1] == "ਦਸਵੀਂ"
    assert [w.spoken for w in pronounce_line("ਸਲੋਕ ਮਹਲਾ ੯ ॥")][-1] == "ਨੌਵਾਂ"


def test_line():
    words = pronounce_line("ਆਦਿ ਸਚੁ ਜੁਗਾਦਿ ਸਚੁ ॥")
    assert [w.spoken for w in words] == ["ਆਦ", "ਸਚ", "ਜੁਗਾਦ", "ਸਚ"]
