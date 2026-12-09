"""Load the demo calls in data/transcripts/ (source 'demo'). --reset deletes the demo calls first (and, by cascade,
their jobs, runs, drafts, reviews and commitments), so the demo can start again from zero."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.calls import create_call  # noqa: E402
from app.db import ROOT, connect  # noqa: E402
from app.transcript import read_header  # noqa: E402


def seed(reset: bool = False) -> list[tuple[str, int, bool]]:
    out = []
    with connect(autocommit=True) as conn:
        if reset:
            conn.execute("DELETE FROM calls WHERE source = 'demo'")
        for path in sorted((ROOT / "data/transcripts").glob("*.txt")):
            text = path.read_text(encoding="utf-8")
            h = read_header(text)
            r = create_call(conn, source="demo", external_id=h["external_id"], transcript=text,
                            call_date=date.fromisoformat(h["date"]), timezone=h["timezone"], title=h.get("title", ""),
                            read_only=h.get("read_only", "no") == "yes")
            out.append((h["external_id"], r.call_id, r.created))
    return out


if __name__ == "__main__":
    for ext, call_id, created in seed(reset="--reset" in sys.argv):
        print(f"{ext}: call {call_id} ({'created' if created else 'already there'})")
