"""Step 5: with WORKER_MODE=embedded the web process runs the worker, and /health says whether it is alive."""
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app import extract
from app.main import app
from tests.fakes import FakeModel

ANA = (Path(__file__).resolve().parent.parent / "data/transcripts/ana-2026-11-23.txt").read_text(encoding="utf-8")
BODY = {"source": "demo", "external_id": "ana-2026-11-23", "call_date": "2026-11-23",
        "timezone": "America/Bogota", "title": "Ana", "transcript": ANA}


def test_embedded_worker_processes_an_upload(db, conn, monkeypatch):
    monkeypatch.setenv("DEMO_KEY", "k")
    monkeypatch.setenv("WORKER_MODE", "embedded")
    monkeypatch.setattr(extract, "ClaudeExtractor", FakeModel)      # no API cost
    with TestClient(app) as client:
        assert client.get("/health").json()["worker"] == "alive"
        call_id = client.post("/calls", json=BODY, headers={"X-Demo-Key": "k"}).json()["id"]
        deadline = time.monotonic() + 30
        while client.get(f"/calls/{call_id}").json()["job"]["state"] != "done":
            assert time.monotonic() < deadline, "the embedded worker did not process the job"
            time.sleep(0.5)
    assert conn.execute("SELECT count(*) FROM drafts").fetchone()[0] == 3


def test_without_worker_mode_there_is_no_worker(db, monkeypatch):
    monkeypatch.delenv("WORKER_MODE", raising=False)
    with TestClient(app) as client:
        assert client.get("/health").json()["worker"] == "off"
