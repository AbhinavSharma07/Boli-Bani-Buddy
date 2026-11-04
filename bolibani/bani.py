import json
import re
from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby
from pathlib import Path

from .pronounce import pronounce_line

BANIS_DIR = Path(__file__).resolve().parent.parent / "data" / "banis"
TRADITIONS = {
    "sgpc": "SGPC Rehat Maryada",
    "taksal": "Damdami Taksal",
    "buddhadal": "Budha Dal",
}
DEFAULT_TRADITION = "sgpc"
ENABLED_BANIS = ["japji_sahib"]
ALL_TRADITIONS = "all"
_LINE_END = re.compile(r"\|+[\d|]*")


def roman_words(transliteration):
    return [t for t in transliteration.split() if not _LINE_END.fullmatch(t)]


def _roman(word, roman):
    if word.rules == ("short_word",) and word.spoken.endswith("ਿ") and not roman.endswith("i"):
        return roman + "i"
    return roman


@dataclass(frozen=True)
class Line:
    id: int
    ang: int
    pauri: int
    header: int
    gurmukhi: str
    larivaar: str
    transliteration: str
    translation: str
    translation_pa: str
    visraam: tuple
    words: tuple

    def to_dict(self):
        roman = roman_words(self.transliteration)
        aligned = len(roman) == len(self.words)
        return {
            "id": self.id,
            "ang": self.ang,
            "pauri": self.pauri,
            "header": self.header,
            "gurmukhi": self.gurmukhi,
            "larivaar": self.larivaar,
            "transliteration": self.transliteration,
            "translation": self.translation,
            "translation_pa": self.translation_pa,
            "visraam": list(self.visraam),
            "words": [
                {**w.to_dict(), "roman": _roman(w, roman[i]) if aligned else None}
                for i, w in enumerate(self.words)
            ],
        }


@dataclass(frozen=True)
class Bani:
    slug: str
    name: dict
    source: str
    lines: tuple
    numbered: str = None
    tradition: str = DEFAULT_TRADITION
    has_versions: bool = False

    def line(self, line_id):
        return next(l for l in self.lines if l.id == line_id)

    def _paragraphs(self):
        return [list(g) for _, g in groupby(self.lines, key=lambda l: l.pauri)]

    def sections(self):
        whole_shabads = not self.numbered and any(_SHABAD_END.search(l.gurmukhi) for l in self.lines)
        parts, pending, open_shabad = [], [], False
        for group in self._paragraphs():
            if group[0].header == MANGAL and not parts:
                title = MOOL_MANTAR if group[0].gurmukhi.startswith(MOOL_MANTAR_START) else "Mangal"
                parts.append([title, None, list(group)])
            elif group[0].header:
                pending.extend(group)
                open_shabad = False
            elif whole_shabads and open_shabad and not pending:
                parts[-1][2].extend(group)
            else:
                headings = [l for l in pending if l.header != MANGAL] or pending
                heading = _heading(headings[-1].gurmukhi) if headings else None
                if self.numbered:
                    number = _ending_number(group[-1].gurmukhi)
                    title = f"{self.numbered} {number}" if number else _opening(group[0].gurmukhi)
                    if heading and len(heading.split()) <= LABEL_WORDS:
                        title, heading = heading, None
                else:
                    title = _opening(group[0].gurmukhi)
                parts.append([title, heading, list(pending + group)])
                pending = []
            if not group[0].header:
                open_shabad = not _SHABAD_END.search(group[-1].gurmukhi)
        if pending:
            parts.append([_heading(pending[-1].gurmukhi), None, list(pending)])
        return [Section(i, title, heading, tuple(lines)) for i, (title, heading, lines) in enumerate(parts)]


@dataclass(frozen=True)
class Section:
    index: int
    title: str
    heading: str
    lines: tuple

    def to_dict(self):
        return {"index": self.index, "title": self.title, "heading": self.heading,
                "lines": [l.to_dict() for l in self.lines]}


MANGAL = 1
MOOL_MANTAR = "Mool Mantar"
MOOL_MANTAR_START = "ੴ ਸਤਿ ਨਾਮੁ"
LABEL_WORDS = 2
_ENDING = re.compile(r"((?:॥\s*[੦-੯]+\s*)+)॥\s*$")
_SHABAD_END = re.compile(r"॥\s*[੦-੯]+\s*॥\s*[੦-੯]+\s*॥")
_DIGITS = str.maketrans("੦੧੨੩੪੫੬੭੮੯", "0123456789")
_NUMBER = re.compile(r"[੦-੯0-9]+")


def _ending_number(gurmukhi):
    m = _ENDING.search(gurmukhi)
    return int(_NUMBER.findall(m.group(1))[0].translate(_DIGITS)) if m else None


def _clean(gurmukhi):
    return " ".join(t for t in gurmukhi.replace("॥", " ").split() if not _NUMBER.fullmatch(t))


def _heading(gurmukhi):
    return " ".join(gurmukhi.replace("॥", " ").split())


def _opening(gurmukhi, words=4):
    tokens = _clean(gurmukhi).split()
    return " ".join(tokens[:words]) + ("…" if len(tokens) > words else "")


def available_banis():
    return [slug for slug in ENABLED_BANIS if (BANIS_DIR / f"{slug}.json").exists()]


@lru_cache(maxsize=None)
def load_bani(slug, tradition=DEFAULT_TRADITION):
    raw = json.loads((BANIS_DIR / f"{slug}.json").read_text(encoding="utf-8"))
    keep = [l for l in raw["lines"] if tradition == ALL_TRADITIONS or tradition in l.get("traditions", [tradition])]
    lines = tuple(
        Line(
            id=l["id"],
            ang=l["ang"],
            pauri=l["pauri"],
            header=l["header"],
            gurmukhi=l["gurmukhi"],
            larivaar=l["larivaar"],
            transliteration=l["transliteration"],
            translation=l["translation"],
            translation_pa=l.get("translation_pa"),
            visraam=tuple((int(v["word"]), v["type"]) for v in l["visraam"]),
            words=tuple(pronounce_line(l["gurmukhi"])),
        )
        for l in keep
    )
    has_versions = any(set(l.get("traditions", TRADITIONS)) & set(TRADITIONS) < set(TRADITIONS) for l in raw["lines"])
    return Bani(raw["slug"], raw["name"], raw["source"], lines, raw.get("numbered"), tradition, has_versions)
