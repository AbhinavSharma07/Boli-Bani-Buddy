import json
from functools import lru_cache
from pathlib import Path

VOICE_DIR = Path(__file__).resolve().parent.parent / "data" / "voice"
SOURCES = ["google", "mms"]
WORD_MIN = 80
LINE_MIN = 70


def load_checks(path):
    if not path.exists():
        return {"sources": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if "sources" not in data:
        data = {"sources": {"mms": {"lines": data.get("lines", {})}}}
    return data


@lru_cache(maxsize=16)
def _checks(path, mtime):
    return load_checks(path)


def _entry(slug, source, line_id, slow):
    path = VOICE_DIR / f"{slug}.json"
    data = _checks(path, path.stat().st_mtime if path.exists() else 0)
    lines = data["sources"].get(source, {}).get("lines", {})
    return lines.get(str(line_id), {}).get("slow" if slow else "normal")


class VoiceChecks:
    def __init__(self, sources=SOURCES):
        self.sources = sources

    def line_source(self, slug, line_id, slow=False):
        for source in self.sources:
            entry = _entry(slug, source, line_id, slow)
            scores = [s for s, _, _ in entry["words"] if s is not None] if entry else []
            if scores and all(s >= LINE_MIN for s in scores):
                return source
        return None

    def word_clip(self, slug, line_id, index, slow=False):
        for source in self.sources:
            entry = _entry(slug, source, line_id, slow)
            if not entry or index >= len(entry["words"]):
                continue
            score, start, end = entry["words"][index]
            if score is not None and score >= WORD_MIN:
                return source, start, end
        return None
