import pytest

from bolibani import available_banis, load_bani
from bolibani.bani import roman_words

SILENT = {"silent_aunkar", "silent_sihari", "silent_sihari_haha"}


@pytest.fixture(scope="module")
def japji():
    return load_bani("japji_sahib")


def test_available():
    assert "japji_sahib" in available_banis()


def test_structure(japji):
    assert len(japji.lines) == 385
    assert japji.lines[0].ang == 1
    assert japji.lines[-1].ang == 8
    assert japji.lines[0].words[0].text == "ੴ"


def test_every_line_aligns_with_transliteration(japji):
    for line in japji.lines:
        assert len(roman_words(line.transliteration)) == len(line.words), line.gurmukhi


def test_rules_agree_with_banidb_transliteration(japji):
    disagreements = []
    for line in japji.lines:
        for w, r in zip(line.words, roman_words(line.transliteration)):
            r = r.lower()
            if SILENT & set(w.rules) and r[-1] in "iu":
                disagreements.append((w.text, r))
            if "spoken_aunkar_haha" in w.rules and not r.endswith("u"):
                disagreements.append((w.text, r))
            if "spoken_sihari_haha" in w.rules and not r.endswith("eh") and not r.endswith("eeh"):
                disagreements.append((w.text, r))
    assert disagreements == []


def test_to_dict_carries_roman(japji):
    d = japji.lines[2].to_dict()
    assert [w["roman"] for w in d["words"]] == ["aadh", "sach", "jugaadh", "sach"]
    assert d["words"][1]["spoken"] == "ਸਚ"
