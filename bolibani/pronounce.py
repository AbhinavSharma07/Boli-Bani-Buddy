import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .gurmukhi import AUNKAR, CONSONANTS, HAHA, SIHARI, akhar_count, final_consonant, normalize, tokenize

EXCEPTIONS_PATH = Path(__file__).resolve().parent.parent / "data" / "pronunciation_exceptions.json"

RULES = {
    "silent_aunkar": "Aunkar (ੁ) at the end of a word is a grammar marker, not a sound. ਨਾਮੁ is read 'naam'.",
    "silent_sihari": "Sihari (ਿ) at the end of a word is a grammar marker, not a sound. ਹੁਕਮਿ is read 'hukam'.",
    "spoken_aunkar_haha": "Aunkar on a final ਹ after an 'a' sound is spoken. ਰਾਹੁ is read 'raahu'.",
    "silent_aunkar_haha": "Aunkar on a final ਹ after an e, o, i or u sound is not spoken. ਮੋਹੁ is read 'moh', ਜਪਿਹੁ is read 'japih'.",
    "spoken_sihari_haha": "Sihari on a final ਹ after an 'a' sound makes it 'eh'. ਕਰਹਿ is read 'kareh', ਪਾਹਿ is read 'paeh'.",
    "silent_sihari_haha": "Sihari on a final ਹ after an e, o or u sound is not spoken. ਹੋਹਿ is read 'hoh'.",
    "short_word": "A one-letter word keeps its aunkar or sihari. ਸੁ is read 'su', ਕਿ is read 'ki'.",
    "mahala": "The number after ਮਹਲਾ or ਪਾਤਿਸ਼ਾਹੀ is read as an ordinal. ਮਹਲਾ ੧ is read 'mahalaa pahilaa'.",
    "mahala_short": "ਮਃ is short for ਮਹਲਾ and is read 'mahalaa'.",
    "exception": "This word has a fixed traditional pronunciation.",
}

FRONT_BACK_VOWELS = frozenset("ੇੈੋੌੁੂਏਐਓਔਉਊ")
A_SOUNDS = frozenset("ਾਅਆ")
MAHALA = "ਮਹਲਾ"
MAHALA_SHORT = "ਮਃ"
ORDINAL_AFTER = frozenset(normalize(w) for w in (MAHALA, MAHALA_SHORT, "ਪਾਤਿਸਾਹੀ", "ਪਾਤਿਸ਼ਾਹੀ"))

MAHALA_ORDINALS = {
    "੧": "ਪਹਿਲਾ", "੨": "ਦੂਜਾ", "੩": "ਤੀਜਾ", "੪": "ਚਉਥਾ", "੫": "ਪੰਜਵਾਂ", "੯": "ਨੌਵਾਂ", "੧੦": "ਦਸਵੀਂ",
}


@dataclass(frozen=True)
class Word:
    text: str
    spoken: str
    rules: tuple = ()
    note: str = None

    @property
    def changed(self):
        return self.spoken != self.text

    def to_dict(self):
        return {"text": self.text, "spoken": self.spoken, "rules": list(self.rules), "note": self.note}


@lru_cache(maxsize=1)
def load_exceptions(path=EXCEPTIONS_PATH):
    if not Path(path).exists():
        return {}
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return {normalize(k): v for k, v in raw.items()}


def pronounce_word(word, exceptions=None):
    word = normalize(word)
    exceptions = load_exceptions() if exceptions is None else exceptions
    if word in exceptions:
        entry = exceptions[word]
        return Word(word, normalize(entry["spoken"]), ("exception",), entry.get("note"))

    last = word[-1:]
    if last not in (AUNKAR, SIHARI) or final_consonant(word) is None:
        return Word(word, word)
    if akhar_count(word) == 1:
        return Word(word, word, ("short_word",))
    if last == AUNKAR:
        if final_consonant(word) == HAHA:
            before = word[-3:-2]
            if before in A_SOUNDS or before in CONSONANTS:
                return Word(word, word, ("spoken_aunkar_haha",))
            return Word(word, word[:-1], ("silent_aunkar_haha",))
        return Word(word, word[:-1], ("silent_aunkar",))
    if final_consonant(word) == HAHA and akhar_count(word) > 1:
        if word[-3:-2] in FRONT_BACK_VOWELS:
            return Word(word, word[:-1], ("silent_sihari_haha",))
        return Word(word, word, ("spoken_sihari_haha",))
    return Word(word, word[:-1], ("silent_sihari",))


def pronounce_line(line, exceptions=None):
    raw_tokens = normalize(line).split()
    words = []
    for i, token in enumerate(raw_tokens):
        if token in MAHALA_ORDINALS and i > 0 and normalize(raw_tokens[i - 1]) in ORDINAL_AFTER:
            words.append(Word(token, MAHALA_ORDINALS[token], ("mahala",)))
            continue
        if token == MAHALA_SHORT:
            words.append(Word(token, MAHALA, ("mahala_short",)))
            continue
        words.extend(pronounce_word(t, exceptions) for t in tokenize(token))
    return words


def explain(rule):
    return RULES.get(rule, "")
