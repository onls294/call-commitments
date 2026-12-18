"""Step 4: review and follow-up screens. Against the Neon branch `tests`, with the fake model (no API cost)."""
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import worker
from app.calls import create_call
from app.main import app
from app.schemas import Extraction, ProposedCommitment
from tests.fakes import FakeModel

ANA = (Path(__file__).resolve().parent.parent / "data/transcripts/ana-2026-11-23.txt").read_text(encoding="utf-8")
KEY = "test-key"


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setenv("DEMO_KEY", KEY)
    return TestClient(app)


def processed_call(conn, transcript=ANA, extraction=None, read_only=False):
    call_id = create_call(conn, source="test", external_id="ana", transcript=transcript, call_date=date(2026, 11, 23),
                          timezone="America/Bogota", title="Ana", read_only=read_only).call_id
    assert worker.process_one(conn, FakeModel(extraction) if extraction else FakeModel()) == "done"
    return call_id


def draft_id(conn, quote_part):
    return conn.execute("SELECT id FROM drafts WHERE quote LIKE %s", (f"%{quote_part}%",)).fetchone()[0]


def form(**overrides):
    data = {"reviewer": "Luis", "description": "Enviar el informe con el detalle por región", "owner_name": "Ana",
            "due_start": "2026-11-27", "due_end": "2026-11-27", "demo_key": KEY}
    data.update(overrides)
    return data


def test_review_screen_shows_quote_minute_and_discarded(client, conn):
    call_id = processed_call(conn)
    html = client.get(f"/calls/{call_id}/review").text
    assert "03:02" in html and "<mark>te envío el informe el viernes con el detalle por región</mark>" in html
    assert "Fri 27 Nov 2026" in html
    assert "Podríamos revisar el presupuesto" in html and "tentative idea" in html   # discarded, with its reason


def test_the_one_minute_demo(client, conn):
    """Ana's call: correct one field, approve, the task is in the list; reviews keeps before/after; drafts unchanged."""
    call_id = processed_call(conn)
    did = draft_id(conn, "te envío el informe")
    draft_before = conn.execute("SELECT * FROM drafts WHERE id = %s", (did,)).fetchone()

    r = client.post(f"/drafts/{did}/approve", data=form(description="Enviar el informe de ventas por región"),
                    follow_redirects=False)
    assert r.status_code == 303

    changes, decision = conn.execute("SELECT changes, decision FROM reviews WHERE draft_id = %s", (did,)).fetchone()
    assert decision == "approved"
    assert changes == {"description": {"before": "Enviar el informe con el detalle por región",
                                       "after": "Enviar el informe de ventas por región"}}
    assert conn.execute("SELECT * FROM drafts WHERE id = %s", (did,)).fetchone() == draft_before
    page = client.get("/commitments").text
    assert "Enviar el informe de ventas por región" in page and "Fri 27 Nov 2026" in page and "Ana" in page
    assert "Podríamos revisar" not in page


@pytest.mark.parametrize("action", ["approve", "reject"])
@pytest.mark.parametrize("key", [None, "wrong"])
def test_approve_and_reject_without_the_key_are_401_and_store_nothing(client, conn, action, key):
    processed_call(conn)
    did = draft_id(conn, "te envío el informe")
    data = form(demo_key=key or "")
    assert client.post(f"/drafts/{did}/{action}", data=data).status_code == 401
    assert conn.execute("SELECT count(*) FROM reviews").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM commitments").fetchone()[0] == 0


def test_key_in_header_works_for_direct_api_calls(client, conn):
    processed_call(conn)
    did = draft_id(conn, "te envío el informe")
    data = form(demo_key="")
    r = client.post(f"/drafts/{did}/approve", data=data, headers={"X-Demo-Key": KEY}, follow_redirects=False)
    assert r.status_code == 303


def test_approving_twice_creates_one_task(client, conn):
    processed_call(conn)
    did = draft_id(conn, "te envío el informe")
    assert client.post(f"/drafts/{did}/approve", data=form(), follow_redirects=False).status_code == 303
    assert client.post(f"/drafts/{did}/approve", data=form()).status_code == 409
    assert client.post(f"/drafts/{did}/reject", data=form()).status_code == 409
    assert conn.execute("SELECT count(*) FROM commitments").fetchone()[0] == 1


def test_reject_stores_the_review_and_no_task(client, conn):
    processed_call(conn)
    did = draft_id(conn, "Yo me encargo")
    assert client.post(f"/drafts/{did}/reject", data=form(), follow_redirects=False).status_code == 303
    assert conn.execute("SELECT decision FROM reviews WHERE draft_id = %s", (did,)).fetchone()[0] == "rejected"
    assert conn.execute("SELECT count(*) FROM commitments").fetchone()[0] == 0


def test_discarded_items_cannot_be_approved(client, conn):
    processed_call(conn)
    did = draft_id(conn, "Podríamos revisar")
    assert client.post(f"/drafts/{did}/approve", data=form()).status_code == 422


def test_read_only_calls_cannot_be_changed(client, conn):
    call_id = processed_call(conn, read_only=True)
    did = draft_id(conn, "te envío el informe")
    assert client.post(f"/drafts/{did}/approve", data=form()).status_code == 403
    assert "<form" not in client.get(f"/calls/{call_id}/review").text


def test_clearing_the_date_stores_no_date(client, conn):
    processed_call(conn)
    did = draft_id(conn, "te envío el informe")
    client.post(f"/drafts/{did}/approve", data=form(due_start="", due_end=""), follow_redirects=False)
    assert conn.execute("SELECT due_kind, due_start FROM commitments").fetchone() == ("none", None)


def test_call_text_is_escaped_before_highlighting(client, conn):
    """A transcript line with <script> must come out as text, also inside the highlighted quote (XSS)."""
    hostile = "00:05 · Ana: Te mando <script>alert(1)</script> el viernes.\n00:10 · Julián: Gracias.\n"
    extraction = Extraction(commitments=[ProposedCommitment(
        description="<b>Mandar</b>", owner_kind="speaker", owner_name="Ana", due_phrase="el viernes",
        quote="Te mando <script>alert(1)</script> el viernes.", start_line=1, end_line=1)], discarded=[])
    call_id = processed_call(conn, transcript=hostile, extraction=extraction)
    html = client.get(f"/calls/{call_id}/review").text
    assert "<script>alert(1)" not in html and "<b>Mandar</b>" not in html   # the page's own script is not from the call
    assert "<mark>Te mando &lt;script&gt;alert(1)&lt;/script&gt; el viernes.</mark>" in html


def test_review_screen_remembers_name_and_key_in_the_tab_only(client):
    html = client.get("/jobs").text                       # base.html: every screen
    assert "sessionStorage" in html and "localStorage" not in html
