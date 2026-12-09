"""Step 2: upload is idempotent, conflicting content is a 409, and writes need the demo key."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

ANA = (Path(__file__).resolve().parent.parent / "data/transcripts/ana-2026-11-23.txt").read_text(encoding="utf-8")
KEY = "test-key"
BODY = {"source": "demo", "external_id": "ana-2026-11-23", "call_date": "2026-11-23",
        "timezone": "America/Bogota", "title": "Ana", "transcript": ANA}


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setenv("DEMO_KEY", KEY)
    return TestClient(app)


def counts(conn):
    return tuple(conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("calls", "utterances", "jobs"))


def test_same_post_twice_is_one_call_one_job_same_id(client, conn):
    first = client.post("/calls", json=BODY, headers={"X-Demo-Key": KEY})
    second = client.post("/calls", json=BODY, headers={"X-Demo-Key": KEY})
    assert first.status_code == 201 and second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert counts(conn) == (1, 14, 1)


def test_same_external_id_with_other_text_is_409_and_changes_nothing(client, conn):
    client.post("/calls", json=BODY, headers={"X-Demo-Key": KEY})
    changed = dict(BODY, transcript=ANA.replace("el viernes", "el jueves"))
    r = client.post("/calls", json=changed, headers={"X-Demo-Key": KEY})
    assert r.status_code == 409
    assert counts(conn) == (1, 14, 1)


def test_whitespace_only_change_is_the_same_call(client, conn):
    client.post("/calls", json=BODY, headers={"X-Demo-Key": KEY})
    r = client.post("/calls", json=dict(BODY, transcript=ANA.replace("\n", "\n\n")), headers={"X-Demo-Key": KEY})
    assert r.status_code == 200 and counts(conn) == (1, 14, 1)


@pytest.mark.parametrize("headers", [{}, {"X-Demo-Key": "wrong"}])
def test_upload_without_the_key_is_401_and_stores_nothing(client, conn, headers):
    assert client.post("/calls", json=BODY, headers=headers).status_code == 401
    assert counts(conn) == (0, 0, 0)


def test_unset_demo_key_fails_closed(client, conn, monkeypatch):
    monkeypatch.delenv("DEMO_KEY")
    assert client.post("/calls", json=BODY, headers={"X-Demo-Key": ""}).status_code == 401


def test_malformed_transcript_is_422_and_stores_nothing(client, conn):
    r = client.post("/calls", json=dict(BODY, transcript="esto no es una transcripción"), headers={"X-Demo-Key": KEY})
    assert r.status_code == 422 and counts(conn) == (0, 0, 0)


def test_status_endpoint(client, conn):
    call_id = client.post("/calls", json=BODY, headers={"X-Demo-Key": KEY}).json()["id"]
    status = client.get(f"/calls/{call_id}").json()
    assert status["utterances"] == 14 and status["job"]["state"] == "ready" and status["job"]["attempts"] == 0
    assert client.get("/calls/999999").status_code == 404


def test_concurrent_identical_posts_store_one_call(db, monkeypatch, conn):
    """Two requests at the same time: ON CONFLICT waits for the first, the second gets its id."""
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv("DEMO_KEY", KEY)
    c = TestClient(app)
    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(lambda _: c.post("/calls", json=BODY, headers={"X-Demo-Key": KEY}), range(4)))
    assert sorted(r.status_code for r in results) == [200, 200, 200, 201]
    assert len({r.json()["id"] for r in results}) == 1
    assert counts(conn) == (1, 14, 1)
