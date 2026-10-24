import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .pronounce import pronounce_line

BANIS_DIR = Path(__file__).resolve().parent.parent / "data" / "banis"
_LINE_END = re.compile(r"\|+[\d|]*")


def roman_words(transliteration):
    return [t for t in transliteration.split() if not _LINE_END.fullmatch(t)]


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
            "visraam": list(self.visraam),
            "words": [
                {**w.to_dict(), "roman": roman[i] if aligned else None}
                for i, w in enumerate(self.words)
            ],
        }


@dataclass(frozen=True)
class Bani:
    slug: str
    name: dict
    source: str
    lines: tuple

    def line(self, line_id):
        return next(l for l in self.lines if l.id == line_id)

    def pauris(self):
        groups = {}
        for line in self.lines:
            groups.setdefault(line.pauri, []).append(line)
        return groups

    def sections(self):
        sections, pending = [], []
        for group in self.pauris().values():
            if group[0].header == MANGAL:
                sections.append(Section(len(sections), "Mangal", tuple(group)))
            elif group[0].header:
                pending.extend(group)
            else:
                if pending:
                    title = _clean(pending[-1].gurmukhi)
                else:
                    number = _ending_number(group[-1].gurmukhi)
                    title = f"Pauri {number}" if number else _clean(group[0].gurmukhi)
                sections.append(Section(len(sections), title, tuple(pending + group)))
                pending = []
        if pending:
            sections.append(Section(len(sections), _clean(pending[-1].gurmukhi), tuple(pending)))
        return sections


@dataclass(frozen=True)
class Section:
    index: int
    title: str
    lines: tuple

    def to_dict(self):
        return {"index": self.index, "title": self.title, "lines": [l.to_dict() for l in self.lines]}


MANGAL = 1
_ENDING = re.compile(r"॥\s*([੦-੯]+)\s*॥\s*$")
_DIGITS = str.maketrans("੦੧੨੩੪੫੬੭੮੯", "0123456789")


def _ending_number(gurmukhi):
    m = _ENDING.search(gurmukhi)
    return int(m.group(1).translate(_DIGITS)) if m else None


def _clean(gurmukhi):
    return gurmukhi.replace("॥", "").strip()


def available_banis():
    return sorted(p.stem for p in BANIS_DIR.glob("*.json"))


@lru_cache(maxsize=None)
def load_bani(slug):
    raw = json.loads((BANIS_DIR / f"{slug}.json").read_text(encoding="utf-8"))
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
            visraam=tuple((v["word"], v["type"]) for v in l["visraam"]),
            words=tuple(pronounce_line(l["gurmukhi"])),
        )
        for l in raw["lines"]
    )
    return Bani(raw["slug"], raw["name"], raw["source"], lines)
