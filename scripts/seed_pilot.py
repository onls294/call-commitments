"""Load the pilot calls (pilot/calls/) that each rep reviews IN THE APP, so their drafts are ready before the session.

Each rep gets the warm-up p00 plus three calls in the app; the other three they log by hand from the plain text
(docs/pilot.md). Rep 2 reviews in the app the calls rep 1 logs by hand, and the other way round. Loading costs one model
call per call (8 in all, about USD 0.13 with Opus 5.5 effort low, prompt as set on the worker)."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.calls import create_call  # noqa: E402
from app.db import ROOT, connect  # noqa: E402
from app.transcript import read_header  # noqa: E402

IN_APP = {"a1": ["p00-calentamiento", "p02", "p03", "p06"], "a2": ["p00-calentamiento", "p01", "p04", "p05"]}


def seed(reps: list[str]) -> list[tuple[str, int, bool]]:
    out = []
    with connect(autocommit=True) as conn:
        for rep in reps:
            for stem in IN_APP[rep]:
                text = (ROOT / "pilot/calls" / f"{stem}.txt").read_text(encoding="utf-8")
                h = read_header(text)
                ext = f"{rep}-{stem}"
                r = create_call(conn, source="pilot", external_id=ext, transcript=text,
                                call_date=date.fromisoformat(h["date"]), timezone=h["timezone"],
                                title=h.get("title", ""))
                out.append((ext, r.call_id, r.created))
    return out


if __name__ == "__main__":
    reps = [a for a in sys.argv[1:] if a in IN_APP] or list(IN_APP)
    for ext, call_id, created in seed(reps):
        print(f"{ext}: /calls/{call_id}/review ({'created' if created else 'already there'})")
