import argparse
import json
import sys

from .acoustic import DEFAULT_LANG, DEFAULT_MODEL, AcousticModel, load_audio
from .bani import load_bani
from .scoring import Scorer

MARK = {"correct": "✓", "unclear": "~", "wrong": "✗", "missed": "–", "unchecked": " "}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="bolibani.score")
    parser.add_argument("audio")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--line", type=int, help="line id in the bani")
    target.add_argument("--text", help="any Gurmukhi line")
    parser.add_argument("--bani", default="japji_sahib")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--lang", default=DEFAULT_LANG)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    line = args.text if args.text else load_bani(args.bani).line(args.line)
    scorer = Scorer(AcousticModel(args.model, args.lang or None))
    result = scorer.score(load_audio(args.audio), line)

    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=1))
        return
    print(f"Score {result.score}/100   heard: {result.heard}")
    for w in result.words:
        score = "" if w.score is None else w.score
        print(f" {MARK[w.status]} {w.text:<12} {score!s:>4}  {w.start:>5.2f}-{w.end:<5.2f} heard: {w.heard}")
        if w.tip:
            print(f"      {w.tip}")


if __name__ == "__main__":
    main()
