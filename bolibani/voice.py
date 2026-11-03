import json
from functools import lru_cache
from pathlib import Path

from .speech import SLOW_RATE

ROOT = Path(__file__).resolve().parent.parent
VOICE_DIR = ROOT / "data" / "voice"
RECITATION_DIR = ROOT / "recitation"
RECORDED = "giani"
SOURCES = [RECORDED, "mms", "google"]
WORD_MIN = 80
LINE_MIN = 70
RECORDED_MIN = 60


def load_checks(path):
    if not path.exists():
        return {"sources": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if "sources" not in data:
        data = {"sources": {"mms": {"lines": data.get("lines", {})}}}
    return data


def checks_path(slug, source):
    return RECITATION_DIR / f"{slug}.json" if source == RECORDED else VOICE_DIR / f"{slug}.json"


@lru_cache(maxsize=16)
def _checks(path, mtime):
    return load_checks(path)


def _entry(slug, source, line_id, slow):
    path = checks_path(slug, source)
    data = _checks(path, path.stat().st_mtime if path.exists() else 0)
    lines = data["sources"].get(source, {}).get("lines", {})
    return lines.get(str(line_id), {}).get("slow" if slow else "normal")


def line_passes(source, scores):
    return source == RECORDED or all(s >= LINE_MIN for s in scores)


class VoiceChecks:
    def __init__(self, sources=SOURCES):
        self.sources = sources

    def line_source(self, slug, line_id, slow=False):
        for source in self.sources:
            entry = _entry(slug, source, line_id, slow)
            scores = [s for s, _, _ in entry["words"] if s is not None] if entry else []
            if scores and line_passes(source, scores):
                return source
        return None

    def reciter(self, slug, line_id):
        if self.line_source(slug, line_id) != RECORDED:
            return None
        path = checks_path(slug, RECORDED)
        return _checks(path, path.stat().st_mtime)["sources"][RECORDED].get("voice_model", "Giani ji")

    def line_timing(self, slug, line_id, slow=False):
        source = self.line_source(slug, line_id, slow)
        if source is None:
            return None
        scale = 1 / SLOW_RATE if slow and source == RECORDED else 1
        return [[round(a * scale, 3), round(b * scale, 3)] if s is not None else None
                for s, a, b in _entry(slug, source, line_id, slow)["words"]]

    def word_clip(self, slug, line_id, index, slow=False):
        for source in self.sources:
            entry = _entry(slug, source, line_id, slow)
            if not entry or index >= len(entry["words"]):
                continue
            score, start, end = entry["words"][index]
            if score is not None and (source == RECORDED or score >= WORD_MIN):
                return source, start, end
        return None
