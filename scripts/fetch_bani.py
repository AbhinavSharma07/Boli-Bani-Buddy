import argparse
import json
import urllib.request
from pathlib import Path

API = "https://api.banidb.com/v2/banis/{}"
OUT_DIR = Path(__file__).resolve().parent.parent / "data" / "banis"
TRADITIONS = {"sgpc": "existsSGPC", "medium": "existsMedium", "taksal": "existsTaksal", "buddhadal": "existsBuddhaDal"}


def fetch(bani_id):
    req = urllib.request.Request(API.format(bani_id), headers={"User-Agent": "Boli-Bani-Buddy"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def _clean(text):
    return " ".join(text.rstrip(" ~").split()) if text else None


def convert(raw, slug, numbered=None):
    info = raw["baniInfo"]
    lines = []
    for item in raw["verses"]:
        v = item["verse"]
        translation = v.get("translation") or {}
        lines.append({
            "id": v["verseId"],
            "ang": v["pageNo"],
            "pauri": item["paragraph"],
            "header": item["header"],
            "gurmukhi": v["verse"]["unicode"],
            "larivaar": v["larivaar"]["unicode"],
            "transliteration": v["transliteration"]["en"],
            "translation": _clean((translation.get("en") or {}).get("bdb")),
            "translation_pa": _clean(((translation.get("pu") or {}).get("ss") or {}).get("unicode")),
            "visraam": [{"word": int(p["p"]), "type": p["t"]} for p in (v.get("visraam") or {}).get("sttm", [])],
            "traditions": [name for name, key in TRADITIONS.items() if item.get(key)],
        })
    return {
        "slug": slug,
        "bani_id": info["baniID"],
        "name": {"gurmukhi": info["unicode"], "english": info["english"]},
        "source": "BaniDB (https://banidb.com)",
        **({"numbered": numbered} if numbered else {}),
        "lines": lines,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bani_id", type=int)
    parser.add_argument("slug")
    parser.add_argument("--numbered", metavar="LABEL", help="sections are numbered, e.g. Pauri or Salok")
    args = parser.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    data = convert(fetch(args.bani_id), args.slug, args.numbered)
    out = OUT_DIR / f"{args.slug}.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{out} ({len(data['lines'])} lines)")


if __name__ == "__main__":
    main()
