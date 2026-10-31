import argparse
import io
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bolibani import load_bani, scoring
from bolibani.bani import ALL_TRADITIONS
from bolibani.acoustic import AcousticModel, load_audio
from bolibani.speech import NORMAL_RATE, SLOW_RATE, VOICES
from bolibani.voice import VOICE_DIR, load_checks


def check_line(voice, model, line, rate):
    text = " ".join(w.spoken for w in line.words)
    audio = load_audio(io.BytesIO(voice.wav(text, rate)))
    result = scoring.score_log_probs(model.log_probs(audio), list(line.words), model)
    return {"words": [
        [None if w.score is None else (w.score if w.status == "correct" else 0), w.start, w.end]
        for w in result.words
    ]}


def with_retries(fn, waits=(30, 60, 120, 300, 600)):
    for wait in waits:
        try:
            return fn()
        except Exception as err:
            print(f"\n{err} - retrying in {wait}s", flush=True)
            time.sleep(wait)
    return fn()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("slug")
    parser.add_argument("--source", choices=sorted(VOICES), default="google")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds to wait between lines")
    args = parser.parse_args()

    bani = load_bani(args.slug, ALL_TRADITIONS)
    voice = VOICES[args.source]()
    model = AcousticModel()
    out = VOICE_DIR / f"{args.slug}.json"
    data = load_checks(out)
    lines = data["sources"].setdefault(args.source, {"voice_model": voice.model_id, "lines": {}})["lines"]

    for i, line in enumerate(bani.lines, 1):
        key = str(line.id)
        if key not in lines:
            lines[key] = with_retries(lambda: {
                "normal": check_line(voice, model, line, NORMAL_RATE),
                "slow": check_line(voice, model, line, SLOW_RATE),
            })
            VOICE_DIR.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            time.sleep(args.pause)
        print(f"\rlines {i}/{len(bani.lines)}", end="", flush=True)
    print()
    print(out)


if __name__ == "__main__":
    main()
