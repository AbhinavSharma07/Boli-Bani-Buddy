import pytest

from bolibani import available_banis, load_bani
from bolibani.bani import ALL_TRADITIONS, roman_words

SILENT = {"silent_aunkar", "silent_sihari", "silent_sihari_haha", "silent_aunkar_haha"}


@pytest.fixture(scope="module")
def japji():
    return load_bani("japji_sahib")


def test_available():
    assert available_banis() == ["japji_sahib"]


def test_structure(japji):
    assert len(japji.lines) == 385
    assert japji.lines[0].ang == 1
    assert japji.lines[-1].ang == 8
    assert japji.lines[0].words[0].text == "ੴ"


def test_same_in_every_tradition(japji):
    assert not japji.has_versions
    assert len(load_bani("japji_sahib", "taksal").lines) == len(load_bani("japji_sahib", "buddhadal").lines) == 385


def test_every_line_aligns_with_transliteration(japji):
    for line in japji.lines:
        assert len(roman_words(line.transliteration)) == len(line.words), line.gurmukhi


def test_rules_agree_with_banidb_transliteration():
    disagreements = []
    for line in load_bani("japji_sahib", ALL_TRADITIONS).lines:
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


def test_sections(japji):
    sections = japji.sections()
    titles = [s.title for s in sections]
    assert len(titles) == 41
    assert titles[:3] == ["Mool Mantar", "ਜਪੁ", "Pauri 1"]
    assert titles[-2:] == ["Pauri 38", "ਸਲੋਕੁ"]
    assert sum(len(s.lines) for s in sections) == len(japji.lines)


def test_meanings_in_english_and_punjabi():
    lines = load_bani("japji_sahib", ALL_TRADITIONS).lines
    assert all(l.translation and "~" not in l.translation for l in lines)
    assert [l.id for l in lines if not l.translation_pa] == [390]
    assert load_bani("japji_sahib").line(16).translation_pa.startswith("ਜੇ ਮੈਂ ਲੱਖ ਵਾਰੀ")


def test_one_letter_words_keep_their_sihari_in_english_letters():
    line = next(l for l in load_bani("japji_sahib").lines if l.gurmukhi.startswith("ਫੇਰਿ ਕਿ"))
    words = line.to_dict()["words"]
    assert (words[1]["spoken"], words[1]["roman"]) == ("ਕਿ", "ki")
    assert words[0]["spoken"] == "ਫੇਰ"
