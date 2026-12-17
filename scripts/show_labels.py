"""For Luis's review: each call with its numbered lines and, under it, its labels, so a label can be checked against the
lines it points at without opening two files. Reads only; changes nothing.

    .venv/Scripts/python -m scripts.show_labels --holdout             # the 10 held-out calls (Luis runs it, not Claude)
    .venv/Scripts/python -m scripts.show_labels --holdout2 --proposed # the new set, proposals before review
    .venv/Scripts/python -m scripts.show_labels c27-mezcla-ingles     # one tuning call
"""
import argparse
import json
import sys

from app.transcript import parse_transcript
from scripts.propose_labels import CALLS, ROOT


def show(label_file: dict, calls_dir) -> None:
    text = (calls_dir / f"{label_file['call']}.txt").read_text(encoding="utf-8")
    print("=" * 100 + f"\n{label_file['call']}")
    for u in parse_transcript(text):
        print(f"  L{u.line_no:<3} {u.speaker}: {u.text}")
    print("  -- commitments:")
    for c in label_file.get("commitments", []):
        also = f" also {c['also_lines']}" if c.get("also_lines") else ""
        cond = " CONDITIONAL" if c.get("conditional") else ""
        print(f"   L{c['start_line']}-{c['end_line']}{also} | {c['owner_kind']} {c.get('owner_name', '')} | "
              f"'{c.get('due_phrase', '')}' {c.get('due_start', '')}..{c.get('due_end', '')}{cond} | {c['description']}")
    print("  -- tentative:")
    for t in label_file.get("tentative", []):
        print(f"   L{t['start_line']}-{t['end_line']} | {t['reason']}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("call", nargs="?")
    parser.add_argument("--holdout", action="store_true")
    parser.add_argument("--holdout2", action="store_true")
    parser.add_argument("--proposed", action="store_true", help="with --holdout2: the proposals, before review")
    args = parser.parse_args()
    calls_dir, folder = CALLS, ROOT / "data/gold"
    if args.holdout:
        folder = folder / "holdout"
    if args.holdout2:
        calls_dir = folder / "holdout2" / "calls"
        folder = folder / "holdout2" / ("proposed" if args.proposed else "")
    files = sorted(folder.glob(f"{args.call or '*'}.json"))
    for path in files:
        show(json.loads(path.read_text(encoding="utf-8")), calls_dir)
    print(f"\n{len(files)} calls")
    return 0


if __name__ == "__main__":
    sys.exit(main())
