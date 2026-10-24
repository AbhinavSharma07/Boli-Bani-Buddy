import argparse
import io
import json
import threading
import time
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Response, UploadFile
from fastapi.staticfiles import StaticFiles

from .acoustic import DEFAULT_LANG, DEFAULT_MODEL, SAMPLE_RATE, load_audio
from .align import AlignmentError
from .bani import available_banis, load_bani
from .pronounce import RULES
from .speech import NORMAL_RATE, SLOW_RATE, VOICES
from .voice import VoiceChecks

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
MIN_SECONDS = 0.3
MAX_SECONDS = 60
NO_VOICE = "The computer voice cannot say this correctly yet. Ask your Giani."


def create_app(scorer_factory=None, voices=None, save_dir=None, model_name=DEFAULT_MODEL, preload=False,
               voice=None):
    voice = voice or VoiceChecks()
    voices = voices or VOICES
    if scorer_factory is None:
        def scorer_factory():
            from .acoustic import AcousticModel
            from .scoring import Scorer
            return Scorer(AcousticModel(model_name, DEFAULT_LANG if model_name == DEFAULT_MODEL else None))

    app = FastAPI(title="Boli-Bani-Buddy")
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

    def bani_or_404(slug):
        if slug not in available_banis():
            raise HTTPException(404, f"Unknown bani '{slug}'")
        return load_bani(slug)

    @app.get("/api/banis")
    def banis():
        return [{"slug": s, "name": load_bani(s).name} for s in available_banis()]

    def with_voice(slug, line):
        d = line.to_dict()
        d["voice"] = [voice.line_source(slug, line.id, s) is not None for s in (False, True)]
        for i, w in enumerate(d["words"]):
            w["voice"] = [voice.word_clip(slug, line.id, i, s) is not None for s in (False, True)]
        return d

    @app.get("/api/banis/{slug}")
    def bani(slug: str):
        b = bani_or_404(slug)
        return {
            "slug": b.slug,
            "name": b.name,
            "source": b.source,
            "sections": [
                {"index": s.index, "title": s.title, "lines": [with_voice(slug, l) for l in s.lines]}
                for s in b.sections()
            ],
        }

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
    def speak(bani: str, line: int, word: int = None, slow: bool = False):
        b = bani_or_404(bani)
        try:
            words = b.line(line).words
        except StopIteration:
            raise HTTPException(404, f"Unknown line {line}")
        if word is not None and not 0 <= word < len(words):
            raise HTTPException(404, f"Unknown word {word}")
        text = " ".join(w.spoken for w in words)
        rate = SLOW_RATE if slow else NORMAL_RATE
        if word is None:
            source = voice.line_source(bani, line, slow)
            if source is None:
                raise HTTPException(404, NO_VOICE)
            audio = loaded(f"voice:{source}").wav(text, rate)
        else:
            span = voice.word_clip(bani, line, word, slow)
            if span is None:
                raise HTTPException(404, NO_VOICE)
            source, start, end = span
            audio = loaded(f"voice:{source}").clip(text, start, end, rate)
        return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-cache"})

    @app.post("/api/score")
    def score(bani: str = Form(...), line: int = Form(...), audio: UploadFile = File(...)):
        b = bani_or_404(bani)
        try:
            target = b.line(line)
        except StopIteration:
            raise HTTPException(404, f"Unknown line {line}")

        raw = audio.file.read()
        try:
            samples = load_audio(io.BytesIO(raw))
        except Exception:
            raise HTTPException(400, "Could not read the recording. Send WAV, FLAC or OGG audio.")
        seconds = len(samples) / SAMPLE_RATE
        if seconds < MIN_SECONDS:
            raise HTTPException(422, "The recording is too short. Hold the button and recite the whole line.")
        if seconds > MAX_SECONDS:
            raise HTTPException(422, f"The recording is longer than {MAX_SECONDS} seconds.")

        try:
            result = scorer().score(samples, target).to_dict()
        except AlignmentError:
            raise HTTPException(422, "The recording is too short for this line. Recite the whole line.")
        result["line"] = line

        if save_dir:
            stem = Path(save_dir) / f"{bani}_{line}_{time.strftime('%Y%m%d-%H%M%S')}"
            stem.parent.mkdir(parents=True, exist_ok=True)
            stem.with_suffix(".wav").write_bytes(raw)
            stem.with_suffix(".json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        return result

    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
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
    args = parser.parse_args()
    app = create_app(save_dir=args.save, model_name=args.model, preload=args.preload)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
