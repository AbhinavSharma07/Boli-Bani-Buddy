import re
import unicodedata

NUKTA = "਼"
VIRAMA = "੍"
SIHARI = "ਿ"
AUNKAR = "ੁ"
HAHA = "ਹ"
EK_ONKAR = "ੴ"

CONSONANTS = frozenset(
    [chr(c) for c in range(0x0A15, 0x0A3A)] + [chr(c) for c in range(0x0A59, 0x0A5F)]
)
VOWEL_LETTERS = frozenset([chr(c) for c in range(0x0A05, 0x0A15)] + ["ੲ", "ੳ"])
DIGITS = "੦੧੨੩੪੫੬੭੮੯"

_PUNCT = re.compile(r"[॥।।॥;,.\[\]()]|[" + DIGITS + r"0-9]")


def normalize(text):
    return unicodedata.normalize("NFC", text)


def clean_token(token):
    return _PUNCT.sub("", token)


def tokenize(line):
    return [t for t in (clean_token(tok) for tok in normalize(line).split()) if t]


def akhar_count(word):
    count = 0
    prev = ""
    for ch in word:
        if (ch in CONSONANTS or ch in VOWEL_LETTERS or ch == EK_ONKAR) and prev != VIRAMA:
            count += 1
        prev = ch
    return count


def final_consonant(word):
    base = word[:-1]
    if base.endswith(NUKTA):
        base = base[:-1]
    return base[-1] if base and base[-1] in CONSONANTS else None
