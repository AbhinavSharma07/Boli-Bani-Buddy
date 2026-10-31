import argparse
import sys

from .bani import load_bani, roman_words
from .pronounce import explain, pronounce_line


def show_line(line):
    print(f"\nAng {line.ang} · Line {line.id}")
    print(line.gurmukhi)
    roman = roman_words(line.transliteration)
    for i, w in enumerate(line.words):
        r = roman[i] if len(roman) == len(line.words) else ""
        mark = "→ " + w.spoken if w.changed else ""
        print(f"  {w.text:<12} {r:<14} {mark}")
        for rule in w.rules:
            print(f"      · {w.note or explain(rule)}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="bolibani")
    parser.add_argument("--bani", default="japji_sahib")
    parser.add_argument("--section", type=int, help="section number, e.g. 2 for Pauri 1 of Japji Sahib")
    parser.add_argument("--text", help="pronounce any Gurmukhi text")
    args = parser.parse_args()

    if args.text:
        for w in pronounce_line(args.text):
            print(f"{w.text:<12} → {w.spoken:<12} {', '.join(w.rules)}")
        return

    bani = load_bani(args.bani)
    lines = bani.sections()[args.section].lines if args.section is not None else bani.lines[:4]
    for line in lines:
        show_line(line)


if __name__ == "__main__":
    main()
