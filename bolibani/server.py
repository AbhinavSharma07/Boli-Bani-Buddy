import argparse
import io
import json
import threading
import time
import uuid
from dataclasses import replace
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Query, Response, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .acoustic import DEFAULT_LANG, DEFAULT_MODEL, SAMPLE_RATE, AudioTooLong, load_audio
from .align import AlignmentError
from .bani import ALL_TRADITIONS, DEFAULT_TRADITION, TRADITIONS, available_banis, load_bani
from .progress import DEFAULT_DB, ProgressStore
from .pronounce import RULES
from .speech import NORMAL_RATE, SLOW_RATE, VOICES
from .voice import VoiceChecks

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MIN_SECONDS = 0.3
MAX_SECONDS = 60
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
SCORING_SLOTS = 2
NO_VOICE = "The computer voice cannot say this correctly yet. Ask your Giani."


class NewStudent(BaseModel):
    name: str


class WebFiles(StaticFiles):
    async def get_response(self, path, scope):
        if path in (".", "index.html"):
            return HTMLResponse(versioned_index(), headers={"Cache-Control": "no-cache"})
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def versioned_index():
    version = str(int(max(p.stat().st_mtime for p in WEB_DIR.iterdir())))
    html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for asset in ("style.css", "app.js"):
        html = html.replace(f'"{asset}"', f'"{asset}?v={version}"')
    return html


def create_app(scorer_factory=None, voices=None, save_dir=None, model_name=DEFAULT_MODEL, preload=False,
               voice=None, progress=None, private_students=False):
    voice = voice or VoiceChecks()
    progress = progress or ProgressStore(":memory:")
    enabled = available_banis()
    voices = voices or VOICES
    if scorer_factory is None:
        def scorer_factory():
            from .acoustic import AcousticModel
            from .scoring import Scorer
            return Scorer(AcousticModel(model_name, DEFAULT_LANG if model_name == DEFAULT_MODEL else None))

    app = FastAPI(title="Boli-Bani-Buddy")
    scoring_slots = threading.Semaphore(SCORING_SLOTS)
    factories = {"scorer": scorer_factory, **{f"voice:{name}": f for name, f in voices.items()}}
    state = {name: None for name in factories}
    locks = {name: threading.Lock() for name in factories}

    def loaded(name):
        with locks[name]:
            if state[name] is None:
                state[name] = factories[name]()
            return state[name]

    def scorer():
        return loaded("scorer")

    def bani_or_404(slug, tradition=ALL_TRADITIONS):
        if slug not in enabled:
            raise HTTPException(404, f"Unknown bani '{slug}'")
        if tradition != ALL_TRADITIONS and tradition not in TRADITIONS:
            raise HTTPException(404, f"Unknown tradition '{tradition}'")
        return load_bani(slug, tradition)

    def line_or_404(b, line_id):
        try:
            return b.line(line_id)
        except StopIteration:
            raise HTTPException(404, f"Unknown line {line_id}")

    def student_or_404(student_id):
        student = progress.student(student_id)
        if student is None:
            raise HTTPException(404, f"Unknown student {student_id}")
        return student

    @app.get("/api/banis")
    def banis():
        return [{"slug": s, "name": load_bani(s).name} for s in enabled]

    def with_voice(slug, line):
        d = line.to_dict()
        d["voice"] = [voice.line_source(slug, line.id, s) is not None for s in (False, True)]
        d["recited_by"] = voice.reciter(slug, line.id)
        d["timing"] = [voice.line_timing(slug, line.id, s) for s in (False, True)]
        for i, w in enumerate(d["words"]):
            w["voice"] = [voice.word_clip(slug, line.id, i, s) is not None for s in (False, True)]
        return d

    @app.get("/api/traditions")
    def traditions():
        return {"default": DEFAULT_TRADITION, "traditions": TRADITIONS}

    @app.get("/api/banis/{slug}")
    def bani(slug: str, tradition: str = DEFAULT_TRADITION):
        b = bani_or_404(slug, tradition)
        return {
            "slug": b.slug,
            "name": b.name,
            "source": b.source,
            "tradition": b.tradition,
            "has_versions": b.has_versions,
            "sections": [
                {"index": s.index, "title": s.title, "heading": s.heading,
                 "lines": [with_voice(slug, l) for l in s.lines]}
                for s in b.sections()
            ],
        }

    @app.get("/api/students")
    def students(ids: str = None):
        if not private_students:
            return progress.students()
        return progress.students([int(i) for i in ids.split(",") if i.strip().isdigit()] if ids else [])

    @app.post("/api/students")
    def add_student(body: NewStudent):
        try:
            return progress.add_student(body.name)
        except ValueError as err:
            raise HTTPException(422, str(err))

    @app.patch("/api/students/{student_id}")
    def rename_student(student_id: int, body: NewStudent):
        student_or_404(student_id)
        try:
            return progress.rename_student(student_id, body.name)
        except ValueError as err:
            raise HTTPException(422, str(err))

    @app.delete("/api/students/{student_id}")
    def remove_student(student_id: int):
        student_or_404(student_id)
        progress.remove_student(student_id)
        return {"removed": student_id}

    @app.get("/api/students/{student_id}/progress")
    def student_progress(student_id: int, bani: str = None, tz: int = Query(None, ge=-840, le=840)):
        student_or_404(student_id)
        return progress.summary(student_id, bani, tz)

    @app.get("/api/rules")
    def rules():
        return RULES

    @app.get("/api/status")
    def status():
        return {
            "model": model_name,
            "model_loaded": state["scorer"] is not None,
            "voices_loaded": [name.split(":", 1)[1] for name, v in state.items() if name.startswith("voice:") and v],
        }

    @app.get("/api/speak")
    def speak(bani: str, line: int, word: int = None, to: int = None, slow: bool = False):
        words = line_or_404(bani_or_404(bani), line).words
        if word is not None and not 0 <= word < len(words):
            raise HTTPException(404, f"Unknown word {word}")
        if to is not None and (word is None or not word <= to < len(words)):
            raise HTTPException(404, f"Unknown word range {word}-{to}")
        text = " ".join(w.spoken for w in words)
        rate = SLOW_RATE if slow else NORMAL_RATE
        if word is None:
            source = voice.line_source(bani, line, slow)
            if source is None:
                raise HTTPException(404, NO_VOICE)
            audio = loaded(f"voice:{source}").wav(text, rate)
        else:
            span = voice.word_clip(bani, line, word, slow)
            last = voice.word_clip(bani, line, to, slow) if to is not None else span
            if span is None or last is None or last[0] != span[0]:
                raise HTTPException(404, NO_VOICE)
            source, start, end = span[0], span[1], last[2]
            audio = loaded(f"voice:{source}").clip(text, start, end, rate)
        return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-cache"})

    @app.post("/api/score")
    def score(bani: str = Form(...), line: int = Form(...), audio: UploadFile = File(...), student: int = Form(None),
              tz: int = Form(None, ge=-840, le=840), first: int = Form(None), last: int = Form(None)):
        target = line_or_404(bani_or_404(bani), line)
        if student is not None:
            student_or_404(student)
        phrase = first is not None or last is not None
        if phrase:
            if first is None or last is None or not 0 <= first <= last < len(target.words):
                raise HTTPException(422, "Unknown part of the line.")
            target = replace(target, words=target.words[first:last + 1],
                             visraam=tuple((w - first, t) for w, t in target.visraam if first <= w < last))

        raw = audio.file.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "The recording is too large.")
        too_long = f"The recording is longer than {MAX_SECONDS} seconds."
        try:
            samples = load_audio(io.BytesIO(raw), max_seconds=MAX_SECONDS)
        except AudioTooLong:
            raise HTTPException(422, too_long)
        except Exception:
            raise HTTPException(400, "Could not read the recording. Send WAV, FLAC or OGG audio.")
        seconds = len(samples) / SAMPLE_RATE
        if seconds < MIN_SECONDS:
            raise HTTPException(422, "The recording is too short. Hold the button and recite the whole line.")
        if seconds > MAX_SECONDS:
            raise HTTPException(422, too_long)

        try:
            with scoring_slots:
                result = scorer().score(samples, target).to_dict()
        except AlignmentError:
            raise HTTPException(422, "The recording is too short for this line. Recite the whole line.")
        result["line"] = line
        if phrase:
            result["first"] = first
            for p in result.get("pauses", []):
                p["word"] += first

        if save_dir:
            stem = Path(save_dir) / f"{bani}_{line}_{time.strftime('%Y%m%d-%H%M%S')}_{uuid.uuid4().hex[:6]}"
            stem.parent.mkdir(parents=True, exist_ok=True)
            stem.with_suffix(".wav").write_bytes(raw)
            stem.with_suffix(".json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        if student is not None:
            progress.record(student, bani, line, result, first if phrase else None)
            result["progress"] = progress.summary(student, bani, tz)
        return result

    app.mount("/", WebFiles(directory=WEB_DIR, html=True), name="web")
    if preload:
        loaded("scorer")
        for name in voices:
            loaded(f"voice:{name}")
    return app


def main():
    import uvicorn

    parser = argparse.ArgumentParser(prog="bolibani.server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--save", metavar="DIR", help="keep every recording and its result in DIR")
    parser.add_argument("--preload", action="store_true", help="load the speech and voice models at startup")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="student progress database")
    parser.add_argument("--private", action="store_true", help="each browser sees only its own students (for public hosting)")
    args = parser.parse_args()
    app = create_app(save_dir=args.save, model_name=args.model, preload=args.preload, progress=ProgressStore(args.db),
                     private_students=args.private)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
