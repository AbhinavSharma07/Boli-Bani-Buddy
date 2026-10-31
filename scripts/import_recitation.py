import argparse
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bolibani import load_bani, scoring
from bolibani.acoustic import FRAME_SECONDS, SAMPLE_RATE, AcousticModel, load_audio
from bolibani.align import AlignmentError, locate
from bolibani.bani import ALL_TRADITIONS
from bolibani.speech import NORMAL_RATE, RecordedVoice
from bolibani.voice import RECORDED, RECORDED_MIN, checks_path, load_checks
from check_voice import check_line

CHUNK_SECONDS = 30
CONTEXT_SECONDS = 1
PAD_BEFORE = 0.25
PAD_AFTER = 0.35
BLOCK = 8


def quietest(audio, first, last):
    hop = round(FRAME_SECONDS * SAMPLE_RATE)
    last = min(last, len(audio) // hop)
    if last - first < 2:
        return (first + last) // 2 * hop
    frames = audio[first * hop:last * hop].reshape(-1, hop)
    return (first + int(np.argmin((frames ** 2).mean(axis=1)))) * hop + hop // 2


def frame_log_probs(model, audio):
    frames_per_second = round(1 / FRAME_SECONDS)
    chunk, context = CHUNK_SECONDS * SAMPLE_RATE, CONTEXT_SECONDS * SAMPLE_RATE
    parts = []
    for start in range(0, len(audio), chunk):
        a = max(0, start - context)
        lp = model.log_probs(audio[a:start + chunk + context])
        skip = (start - a) // SAMPLE_RATE * frames_per_second
        keep = round(min(chunk, len(audio) - start) / SAMPLE_RATE * frames_per_second)
        parts.append(lp[skip:skip + keep])
        print(f"\rlistening {min(start + chunk, len(audio)) / SAMPLE_RATE / 60:.1f}"
              f"/{len(audio) / SAMPLE_RATE / 60:.1f} min", end="", flush=True)
    print()
    return np.concatenate(parts)


def main():
    parser = argparse.ArgumentParser(description="Cut a recorded recitation into checked line clips")
    parser.add_argument("slug")
    parser.add_argument("audio", help="WAV, MP3, FLAC or OGG recitation of the whole Bani")
    parser.add_argument("--name", default="Giani ji", help="whose voice it is, shown to students")
    parser.add_argument("--window", type=float, default=150, help="seconds ahead to search for the next lines")
    args = parser.parse_args()

    bani = load_bani(args.slug, ALL_TRADITIONS)
    model = AcousticModel()
    voice = RecordedVoice()
    audio = load_audio(args.audio)
    log_probs = scoring.sound_map(model).merge(frame_log_probs(model, audio), model.blank)
    window = round(args.window / FRAME_SECONDS)

    todo = [(line, scoring.encode(" ".join(w.spoken for w in line.words), model)) for line in bani.lines]
    todo = [(line, targets) for line, targets in todo if targets]
    best, texts, pos, i, size, prev_end = {}, {}, 0, 0, BLOCK, 0
    while i < len(todo):
        block = todo[i:i + size]
        try:
            spans = locate(log_probs[pos:pos + window], [t for _, t in block], model.blank)
        except AlignmentError:
            if size == 1:
                print(f"\nrecording ended before line {block[0][0].id}")
                break
            size //= 2
            continue
        keep = len(block) if i + len(block) >= len(todo) else max(1, len(block) // 2)
        for k, ((line, _), (start, end)) in enumerate(zip(block[:keep], spans)):
            start, end = pos + start, pos + end
            next_start = pos + spans[k + 1][0] if k + 1 < len(spans) else len(log_probs)
            a = max(int((start * FRAME_SECONDS - PAD_BEFORE) * SAMPLE_RATE), quietest(audio, prev_end, start), 0)
            b = min(int((end * FRAME_SECONDS + PAD_AFTER) * SAMPLE_RATE), quietest(audio, end, next_start), len(audio))
            prev_end = end
            text = texts[line.id] = " ".join(w.spoken for w in line.words)
            voice.save(text, audio[a:b], SAMPLE_RATE)
            check = check_line(voice, model, line, NORMAL_RATE)
            passing = sum(s is not None and s >= RECORDED_MIN for s, _, _ in check["words"])
            if text in best and best[text][0] >= passing:
                voice.save(text, best[text][1], SAMPLE_RATE)
            else:
                best[text] = (passing, audio[a:b], {"normal": check, "slow": check, "at": round(a / SAMPLE_RATE, 2)})
        pos += spans[keep - 1][1]
        i += keep
        size = BLOCK
        print(f"\rlines {i}/{len(todo)}", end="", flush=True)
    print()

    lines = {str(line_id): best[text][2] for line_id, text in texts.items()}
    clear = sum(all(s is None or s >= RECORDED_MIN for s, _, _ in e["normal"]["words"]) for e in lines.values())
    out = checks_path(args.slug, RECORDED)
    data = load_checks(out)
    data["sources"][RECORDED] = {"voice_model": args.name, "audio": Path(args.audio).name, "lines": lines}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(lines)} of {len(bani.lines)} lines found, {clear} with every word clear to the checker -> {out}")


if __name__ == "__main__":
    main()
