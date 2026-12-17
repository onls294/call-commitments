"""Step 6, the fourth failure: the prompt changes. A new job with prompt v2 makes another run; what was approved does
not change; new drafts are matched against it by line overlap + owner, and when that is unclear they are shown as a
possible duplicate for the person to decide. Nothing is hidden. Fake model only (no API cost)."""
import os
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import extract, matching, worker
from app.calls import create_call
from app.main import app
from app.schemas import Extraction
from tests.fakes import ANA_EXTRACTION, FakeModel

ANA = (Path(__file__).resolve().parent.parent / "data/transcripts/ana-2026-11-23.txt").read_text(encoding="utf-8")
KEY = "test-key"
ANA_TASK = "Enviar el informe con el detalle por región"


def v2_extraction(ana_owner="Ana"):
    """What prompt v2 could answer: shorter descriptions, a slightly different range for Ana's promise."""
    ana, julian = ANA_EXTRACTION.commitments
    return Extraction(
        commitments=[ana.model_copy(update={"description": "Enviar informe por región", "owner_name": ana_owner,
                                            "start_line": 5, "end_line": 5}),
                     julian.model_copy(update={"description": "Pasar contrato firmado a legal"})],
        discarded=ANA_EXTRACTION.discarded)


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setenv("DEMO_KEY", KEY)
    monkeypatch.setattr(extract, "PROMPT_VERSION", "v1")
    return TestClient(app)


def approve_ana_under_v1(client, conn):
    call_id = create_call(conn, source="test", external_id="ana", transcript=ANA, call_date=date(2026, 11, 23),
                          timezone="America/Bogota", title="Ana").call_id
    assert worker.process_one(conn, FakeModel()) == "done"
    draft = conn.execute("SELECT id FROM drafts WHERE owner_name = 'Ana' AND kind = 'commitment'").fetchone()[0]
    r = client.post(f"/drafts/{draft}/approve", follow_redirects=False, data={
        "reviewer": "Luis", "description": ANA_TASK, "owner_name": "Ana", "due_start": "2026-11-27",
        "due_end": "2026-11-27", "demo_key": KEY})
    assert r.status_code == 303
    return call_id


def rerun_with_v2(client, conn, monkeypatch, call_id, extraction):
    monkeypatch.setattr(extract, "PROMPT_VERSION", "v2")
    assert client.post(f"/calls/{call_id}/reprocess", data={"demo_key": KEY}, follow_redirects=False).status_code == 303
    model = FakeModel(extraction)
    assert worker.process_one(conn, model) == "done"
    assert model.prompt_versions == ["v2"]
    return client.get(f"/calls/{call_id}/review").text


def commitments(conn):
    return conn.execute("SELECT id, description, owner_name FROM commitments ORDER BY id").fetchall()


# --- the rule, on its own --------------------------------------------------------------------------------------

def task(start, end, owner, cid=1):
    return matching.Approved(cid, start, end, owner, "a task")


def test_matching_rule():
    assert matching.overlaps(4, 5, 5, 9) and not matching.overlaps(4, 5, 6, 9)       # share a line, or not
    assert matching.match(6, 8, "Ana", [task(4, 5, "Ana")]) is None                    # no shared line: new
    assert matching.match(5, 5, " ana ", [task(4, 5, "Ana")]).kind == "already_approved"   # case and spaces
    assert matching.match(5, 5, "Julián", [task(4, 5, "Ana")]).kind == "possible_duplicate"
    assert matching.match(5, 5, None, [task(4, 5, None)]).kind == "possible_duplicate"     # no owner is unclear
    two = matching.match(4, 6, "Ana", [task(4, 4, "Ana", 1), task(6, 6, "Ana", 2)])
    assert two.kind == "possible_duplicate" and len(two.tasks) == 2


def test_v1_hash_did_not_move():
    """Every job already in production was queued with this hash: if v1 changed by accident, done jobs would look
    like they ran under an older prompt and offer a paid rerun."""
    assert extract.prompt_hash("claude-opus-5-5", "v1") == "0161cba344c71125"
    assert extract.prompt_hash("claude-opus-5-5", "v2") != extract.prompt_hash("claude-opus-5-5", "v1")


# --- the failure, end to end -----------------------------------------------------------------------------------

def test_a_job_runs_with_the_prompt_it_was_queued_with(client, conn, monkeypatch):
    create_call(conn, source="test", external_id="ana", transcript=ANA, call_date=date(2026, 11, 23),
                timezone="America/Bogota")                           # queued under v1
    monkeypatch.setattr(extract, "PROMPT_VERSION", "v2")               # then v2 is deployed before it runs
    model = FakeModel()
    assert worker.process_one(conn, model) == "done"
    assert model.prompt_versions == ["v1"]
    assert conn.execute("SELECT prompt_version FROM runs").fetchone()[0] == "v1"


def test_prompt_change_new_run_approved_untouched_and_the_match_is_shown(client, conn, monkeypatch):
    call_id = approve_ana_under_v1(client, conn)
    before = commitments(conn)
    html = rerun_with_v2(client, conn, monkeypatch, call_id, v2_extraction())
    assert conn.execute("SELECT prompt_version, state FROM jobs ORDER BY id").fetchall() == [("v1", "done"),
                                                                                             ("v2", "done")]
    assert conn.execute("SELECT count(*) FROM runs WHERE status = 'committed'").fetchone()[0] == 2
    assert commitments(conn) == before                                 # the approved task did not change
    # Ana's new draft is on the screen, marked, with the task it matched, and cannot be approved again.
    assert "Enviar informe por región" in html and "already approved" in html and f"task {before[0][0]}" in html
    ana_v2 = conn.execute("SELECT id FROM drafts WHERE description = 'Enviar informe por región'").fetchone()[0]
    assert f'action="/drafts/{ana_v2}/approve"' not in html
    # Julián's was never approved: it is reviewed as usual.
    julian_v2 = conn.execute("SELECT id FROM drafts WHERE description = 'Pasar contrato firmado a legal'").fetchone()[0]
    assert f'action="/drafts/{julian_v2}/approve"' in html


def test_approving_an_already_approved_match_is_refused(client, conn, monkeypatch):
    call_id = approve_ana_under_v1(client, conn)
    rerun_with_v2(client, conn, monkeypatch, call_id, v2_extraction())
    ana_v2 = conn.execute("SELECT id FROM drafts WHERE description = 'Enviar informe por región'").fetchone()[0]
    r = client.post(f"/drafts/{ana_v2}/approve", data={"reviewer": "Luis", "description": "Enviar informe por región",
                                                       "owner_name": "Ana", "demo_key": KEY})
    assert r.status_code == 409
    assert len(commitments(conn)) == 1


def test_unclear_match_is_a_possible_duplicate_and_the_person_decides(client, conn, monkeypatch):
    call_id = approve_ana_under_v1(client, conn)
    html = rerun_with_v2(client, conn, monkeypatch, call_id, v2_extraction(ana_owner="Julián"))
    other = conn.execute("SELECT id FROM drafts WHERE description = 'Enviar informe por región'").fetchone()[0]
    assert "possible duplicate" in html and f'action="/drafts/{other}/approve"' in html     # shown, not hidden
    r = client.post(f"/drafts/{other}/approve", follow_redirects=False, data={
        "reviewer": "Luis", "description": "Enviar informe por región", "owner_name": "Julián", "demo_key": KEY})
    assert r.status_code == 303                                        # the person said it is a second task
    assert len(commitments(conn)) == 2


def test_rerun_is_offered_only_under_another_prompt_and_once(client, conn, monkeypatch):
    call_id = approve_ana_under_v1(client, conn)
    assert "Run again with prompt" not in client.get("/jobs").text   # same prompt: nothing to offer
    assert client.post(f"/calls/{call_id}/reprocess", data={"demo_key": KEY}).status_code == 409
    monkeypatch.setattr(extract, "PROMPT_VERSION", "v2")
    assert "Run again with prompt v2" in client.get("/jobs").text
    assert "Run again with prompt v2" in client.get(f"/calls/{call_id}/review").text
    assert client.post(f"/calls/{call_id}/reprocess", data={"demo_key": KEY}).status_code == 200
    assert client.post(f"/calls/{call_id}/reprocess", data={"demo_key": KEY},
                       follow_redirects=False).status_code == 409          # double click: the v2 job is already ready
    assert conn.execute("SELECT count(*) FROM jobs").fetchone()[0] == 2


def test_a_typo_in_prompt_version_stops_the_app():
    env = dict(os.environ, PROMPT_VERSION="v9")
    r = subprocess.run([sys.executable, "-c", "import app.extract"], env=env, capture_output=True, text=True,
                       cwd=Path(__file__).resolve().parent.parent)
    assert r.returncode != 0 and "unknown PROMPT_VERSION='v9'" in r.stderr
