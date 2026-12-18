"""Step 6: the failures, visible. Injected timeout -> backoff -> dead -> shown in /jobs -> Reprocess.
Against the Neon branch `tests`, with the fake model or the injected fault (no API cost)."""
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import extract, worker
from app.calls import create_call
from app.main import app
from tests.fakes import FakeModel

ANA = (Path(__file__).resolve().parent.parent / "data/transcripts/ana-2026-11-23.txt").read_text(encoding="utf-8")
KEY = "test-key"


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setenv("DEMO_KEY", KEY)
    return TestClient(app)


def add_call(conn, read_only=False):
    return create_call(conn, source="test", external_id="ana", transcript=ANA, call_date=date(2026, 11, 23),
                       timezone="America/Bogota", title="Ana", read_only=read_only).call_id


def kill_with_timeouts(conn):
    """Run the injected timeout until the job is dead, skipping each backoff wait."""
    fault = extract.InjectedTimeout()
    outcomes = []
    for _ in range(4):
        outcomes.append(worker.process_one(conn, fault))
        conn.execute("UPDATE jobs SET run_at = now() WHERE state = 'ready'")
    return outcomes


def test_fault_injection_is_off_unless_asked_and_a_typo_fails_loud(monkeypatch):
    monkeypatch.delenv("FAULT_INJECTION", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-used")
    assert isinstance(extract.make_extractor(), extract.ClaudeExtractor)
    monkeypatch.setenv("FAULT_INJECTION", "timeout")
    assert isinstance(extract.make_extractor(), extract.InjectedTimeout)
    monkeypatch.setenv("FAULT_INJECTION", "crash_after_model")
    assert isinstance(extract.make_extractor(), extract.ClaudeExtractor)    # the real model: the crash comes after it
    monkeypatch.setenv("FAULT_INJECTION", "timeuot")
    with pytest.raises(ValueError):
        extract.make_extractor()


def test_injected_timeout_backs_off_then_dies_and_every_attempt_is_a_run(conn):
    add_call(conn)
    assert kill_with_timeouts(conn) == ["failed:ready"] * 3 + ["failed:dead"]
    assert conn.execute("SELECT state, attempts FROM jobs").fetchone() == ("dead", 4)
    assert conn.execute("SELECT count(*) FROM runs WHERE status = 'failed'").fetchone()[0] == 4
    assert worker.process_one(conn, FakeModel()) is None          # dead stays dead: nothing is retried on its own


def test_jobs_screen_shows_the_dead_job_its_attempts_and_the_button(client, conn):
    call_id = add_call(conn)
    kill_with_timeouts(conn)
    html = client.get("/jobs").text
    assert "dead" in html and "attempt 4 of 4" in html
    assert html.count("injected: FAULT_INJECTION=timeout") >= 4                    # one row per attempt
    assert f'action="/calls/{call_id}/reprocess"' in html
    assert f'action="/calls/{call_id}/reprocess"' in client.get(f"/calls/{call_id}/review").text


def test_reprocess_a_dead_job_then_it_succeeds(client, conn):
    call_id = add_call(conn)
    kill_with_timeouts(conn)
    r = client.post(f"/calls/{call_id}/reprocess", data={"demo_key": KEY}, follow_redirects=False)
    assert r.status_code == 303
    assert worker.process_one(conn, FakeModel()) == "done"
    assert conn.execute("SELECT state, attempts FROM jobs ORDER BY id").fetchall() == [("dead", 4), ("done", 1)]
    assert conn.execute("SELECT count(*) FROM drafts").fetchone()[0] == 3
    assert 'action="/calls/' not in client.get("/jobs").text                       # nothing left to reprocess


def test_reprocess_double_click_makes_one_new_job(client, conn):
    call_id = add_call(conn)
    kill_with_timeouts(conn)
    assert client.post(f"/calls/{call_id}/reprocess", data={"demo_key": KEY}).status_code == 200   # after redirect
    assert client.post(f"/calls/{call_id}/reprocess", data={"demo_key": KEY},
                       follow_redirects=False).status_code == 409                   # latest job is ready, not dead
    assert conn.execute("SELECT count(*) FROM jobs").fetchone()[0] == 2


@pytest.mark.parametrize("key", [None, "wrong"])
def test_reprocess_needs_the_key(client, conn, key):
    call_id = add_call(conn)
    kill_with_timeouts(conn)
    assert client.post(f"/calls/{call_id}/reprocess", data={"demo_key": key or ""}).status_code == 401
    assert conn.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1


def test_a_done_job_is_not_reprocessed(client, conn):
    call_id = add_call(conn)
    assert worker.process_one(conn, FakeModel()) == "done"
    assert client.post(f"/calls/{call_id}/reprocess", data={"demo_key": KEY}).status_code == 409
    assert conn.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1


def test_a_read_only_call_is_not_reprocessed(client, conn):
    call_id = add_call(conn, read_only=True)
    kill_with_timeouts(conn)
    assert client.post(f"/calls/{call_id}/reprocess", data={"demo_key": KEY}).status_code == 403
    assert 'action="/calls/' not in client.get("/jobs").text


class Died(Exception):
    """Stands in for os._exit in tests: the process would end here."""


def test_crash_after_model_dies_before_saving_then_attempt_2_saves_once(conn, monkeypatch):
    monkeypatch.setenv("FAULT_INJECTION", "crash_after_model")
    monkeypatch.setattr(worker, "_die", lambda code: (_ for _ in ()).throw(Died(code)))
    add_call(conn)
    model = FakeModel()
    with pytest.raises(Died):
        worker.process_one(conn, model)                       # attempt 1: the model answered, then the process died
    assert model.calls == 1
    assert conn.execute("SELECT state, attempts FROM jobs").fetchone() == ("running", 1)
    assert conn.execute("SELECT status, attempt, cost_usd > 0 FROM runs").fetchall() == [("pending", 1, True)]  # paid: on record
    assert conn.execute("SELECT count(*) FROM drafts").fetchone()[0] == 0
    assert worker.process_one(conn, model) is None            # its lease still holds: nobody can take it yet
    conn.execute("UPDATE jobs SET locked_until = now() - interval '1 second'")   # 4 minutes later
    assert worker.process_one(conn, model) == "done"          # attempt 2, same variable still set: it saves
    assert conn.execute("SELECT state, attempts FROM jobs").fetchone() == ("done", 2)
    assert conn.execute("SELECT status, attempt, cost_usd > 0 FROM runs ORDER BY attempt").fetchall() == [
        ("lost", 1, True), ("committed", 2, True)]           # attempt 1's cost stays visible, marked lost
    assert conn.execute("SELECT count(*) FROM drafts").fetchone()[0] == 3     # one result, nothing duplicated


def test_screens_warn_while_a_fault_is_still_injected(client, conn, monkeypatch):
    call_id = add_call(conn)
    kill_with_timeouts(conn)
    monkeypatch.delenv("FAULT_INJECTION", raising=False)
    assert 'id="fault-warning"' not in client.get("/jobs").text
    monkeypatch.setenv("FAULT_INJECTION", "timeout")                 # left on after the test (16 Dec)
    for page in ("/jobs", f"/calls/{call_id}/review"):
        html = client.get(page).text
        assert 'id="fault-warning"' in html and "FAULT_INJECTION=timeout" in html
