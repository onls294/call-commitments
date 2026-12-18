"""Record the pilot reps' decisions (pilot/decisiones.csv) through the same code the review screen uses (ui._decide).

The reps reviewed the app's proposals on a plain-text copy, not on the screen (17 Dec 2026); Luis wrote their decisions
down. So the reviewer is stored as "Asesora N (registrado por Claude desde la hoja de Luis)": nobody should read these
rows as approvals made live in the app. Proposal N is the N-th commitment card of the call, in screen order.
The warm-up (p00) is not recorded."""
import csv
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.db import ROOT, connect  # noqa: E402
from app.ui import _decide  # noqa: E402

FIELDS = {"Task": "description", "Owner": "owner_name"}


def edits_from(cambios: str) -> dict:
    edits = {}
    for part in filter(None, (p.strip() for p in cambios.split(";"))):
        field, change = part.split(":", 1)
        after = change.split("->", 1)[1].strip()
        if field.strip() == "Due":
            days = re.findall(r"\d{4}-\d{2}-\d{2}", after)
            edits["due_start"] = date.fromisoformat(days[0])
            edits["due_end"] = date.fromisoformat(days[-1])
        else:
            edits[FIELDS[field.strip()]] = after
    return edits


def main() -> int:
    rows = [r for r in csv.DictReader((ROOT / "pilot/decisiones.csv").open(encoding="utf-8"))
            if not r["llamada"].startswith("p00")]
    with connect() as conn:
        cards = {}
        for call_id in {int(r["call_id"]) for r in rows}:
            cards[call_id] = [dict(zip(("id", "description", "owner_name"), d)) for d in conn.execute(
                """SELECT id, description, owner_name FROM drafts
                   WHERE call_id = %s AND kind = 'commitment'
                     AND run_id = (SELECT max(run_id) FROM drafts WHERE call_id = %s)
                   ORDER BY start_line, id""", (call_id, call_id)).fetchall()]
    for r in rows:
        draft = cards[int(r["call_id"])][int(r["propuesta"]) - 1]
        reviewer = f"Asesora {r['asesora'][1]} (registrado por Claude desde la hoja de Luis)"
        if r["decision"] == "rechazada":
            _decide(draft["id"], "rejected", reviewer, None)
        else:
            edits = edits_from(r["cambios"]) if r["decision"] == "aprobada_con_cambio" else None
            _decide(draft["id"], "approved", reviewer, edits)
        print(f"{r['llamada']} #{r['propuesta']} (draft {draft['id']}): {r['decision']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
