"""Step 3: the queue against a real Postgres (Neon branch `tests`), with a fake model. No mocks of the database."""
import threading
from datetime import date, timedelta
from pathlib import Path

import pytest

from app import queue, worker
from app.calls import create_call
from app.db import connect
from tests.fakes import FakeModel, FatalError, RetryableError

ANA = (Path(__file__).resolve().parent.parent / "data/transcripts/ana-2026-11-23.txt").read_text(encoding="utf-8")


def add_call(conn, external_id="ana"):
    return create_call(conn, source="test", external_id=external_id, transcript=ANA, call_date=date(2026, 11, 23),
                       timezone="America/Bogota").call_id


def expire_lease(conn, job_id):
    conn.execute("UPDATE jobs SET locked_until = now() - interval '1 second' WHERE id = %s", (job_id,))


def job_row(conn, job_id):
    return conn.execute("SELECT state, attempts FROM jobs WHERE id = %s", (job_id,)).fetchone()


def runs_by_status(conn):
    return dict(conn.execute("SELECT status, count(*) FROM runs GROUP BY status").fetchall())


# --- the four queue tests David asked for ---------------------------------------------------------------------

def test_two_workers_never_take_the_same_job(conn, db):
    for i in range(6):
        add_call(conn, f"call-{i}")
    taken: list[int] = []
    lock = threading.Lock()
    barrier = threading.Barrier(2)

    def worker_loop():
        with connect(db, autocommit=True) as c:
            barrier.wait()
            while (job := queue.claim(c)) is not None:
                with lock:
                    taken.append(job.id)

    threads = [threading.Thread(target=worker_loop) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(taken) == [1, 2, 3, 4, 5, 6]          # every job once, none twice


def test_worker_dies_after_the_model_call_another_takes_over_no_duplicates(conn, db):
    add_call(conn)
    with connect(db, autocommit=True) as conn_a:
        job_a = queue.claim(conn_a)                     # worker A takes it, calls the model… and dies
    expire_lease(conn, job_a.id)                        # 4 minutes later the lease has expired
    assert worker.process_one(conn, FakeModel()) == "done"      # worker B takes it over and saves
    # A comes back from the dead and tries to save its (already paid) answer: rejected by lease_id.
    assert queue.complete(conn, job_a, {"input_tokens": 1000, "output_tokens": 500}, []) is False
    assert runs_by_status(conn) == {"committed": 1, "rejected": 1}   # the zombie's cost is still counted
    assert conn.execute("SELECT count(*) FROM drafts").fetchone()[0] == 3
    assert job_row(conn, job_a.id) == ("done", 2)


def test_zombie_writing_with_an_expired_lease_is_rejected(conn):
    add_call(conn)
    model = FakeModel()
    job_id = conn.execute("SELECT id FROM jobs").fetchone()[0]
    model.before_return = lambda: expire_lease(conn, job_id)     # the model takes longer than the lease
    assert worker.process_one(conn, model) == "rejected"
    assert conn.execute("SELECT count(*) FROM drafts").fetchone()[0] == 0
    assert job_row(conn, job_id) == ("running", 1)      # nobody saved: it will be claimed again
    assert worker.process_one(conn, FakeModel()) == "done"
    assert runs_by_status(conn) == {"committed": 1, "rejected": 1}


def test_poison_job_that_kills_its_worker_ends_dead(conn):
    add_call(conn)
    for attempt in range(1, 5):                         # max_attempts = 4: claimed, worker dies, lease expires
        job = queue.claim(conn)
        assert job.attempts == attempt                  # attempts grows at CLAIM time, not at failure time
        expire_lease(conn, job.id)
    assert queue.claim(conn) is None                    # the 5th claim marks it dead instead of retrying forever
    state, attempts = job_row(conn, job.id)
    assert (state, attempts) == ("dead", 4)


# --- retries, fatal errors, duplicates ----------------------------------------------------------------------

def test_retryable_errors_back_off_then_succeed(conn):
    add_call(conn)
    model = FakeModel(errors=[RetryableError("429 rate limited", retry_after=0.0), RetryableError("timeout")])
    job_id = conn.execute("SELECT id FROM jobs").fetchone()[0]
    for _ in range(2):
        assert worker.process_one(conn, model) == "failed:ready"
        conn.execute("UPDATE jobs SET run_at = now() WHERE id = %s", (job_id,))   # skip the wait
    assert worker.process_one(conn, model) == "done"
    assert runs_by_status(conn) == {"failed": 2, "committed": 1}
    assert job_row(conn, job_id) == ("done", 3)


def test_retry_after_is_respected(conn):
    add_call(conn)
    worker.process_one(conn, FakeModel(errors=[RetryableError("429", retry_after=60.0)]))
    wait = conn.execute("SELECT run_at - now() FROM jobs").fetchone()[0]
    assert wait > timedelta(seconds=55)


def test_a_400_or_refusal_is_not_retried(conn):
    add_call(conn)
    assert worker.process_one(conn, FakeModel(errors=[FatalError("refusal (None)", stop_reason="refusal")])) \
        == "failed:dead"
    assert worker.process_one(conn, FakeModel()) is None          # nothing left to do


def test_retryable_errors_run_out_and_the_job_is_dead_and_visible(conn):
    add_call(conn)
    model = FakeModel(errors=[RetryableError("timeout")] * 4)
    for _ in range(4):
        worker.process_one(conn, model)
        conn.execute("UPDATE jobs SET run_at = now()")
    state, attempts = job_row(conn, 1)
    assert (state, attempts) == ("dead", 4)
    assert conn.execute("SELECT last_error FROM jobs").fetchone()[0] == "timeout"


def test_same_job_delivered_twice_gives_one_committed_run(conn):
    add_call(conn)
    job = queue.claim(conn)
    meta = {"input_tokens": 1, "output_tokens": 1}
    assert queue.complete(conn, job, meta, []) is True
    assert queue.complete(conn, job, meta, []) is False          # second delivery of the same result
    assert runs_by_status(conn) == {"committed": 1, "rejected": 1}


def test_reprocess_double_click_creates_one_active_job(conn):
    from app.calls import enqueue
    call_id = add_call(conn)
    assert enqueue(conn, call_id) is None                         # one is already active
    assert conn.execute("SELECT count(*) FROM jobs").fetchone()[0] == 1


# --- what gets saved ----------------------------------------------------------------------------------------

def test_ana_drafts_with_dates_and_quotes_checked_in_code(conn):
    add_call(conn)
    assert worker.process_one(conn, FakeModel()) == "done"
    rows = conn.execute(
        """SELECT d.kind, d.owner_name, d.due_kind, d.due_start, d.quote_check, d.flags, u.start_seconds
           FROM drafts d JOIN utterances u ON u.call_id = d.call_id AND u.line_no = d.end_line
           ORDER BY d.id""").fetchall()
    informe, encargo, presupuesto = rows
    assert informe[:6] == ("commitment", "Ana", "day", date(2026, 11, 27), "exact", [])
    assert encargo[:3] == ("commitment", "Julián", "none") and encargo[5] == []
    assert presupuesto[0] == "discarded"


def test_doubtful_drafts_are_flagged_not_retried(conn):
    from app.schemas import Extraction, ProposedCommitment
    bad = Extraction(commitments=[ProposedCommitment(
        description="Mandar la factura", owner_kind="speaker", owner_name="Pedro", due_phrase="cuando pueda",
        quote="te mando la factura", start_line=4, end_line=5)], discarded=[])
    add_call(conn)
    assert worker.process_one(conn, FakeModel(extraction=bad)) == "done"
    flags, owner_kind = conn.execute("SELECT flags, owner_kind FROM drafts").fetchone()
    assert set(flags) == {"quote_not_found", "ambiguous_owner", "vague_date"} and owner_kind == "other"
    assert runs_by_status(conn) == {"committed": 1}


def test_drafts_are_immutable(conn):
    import psycopg
    add_call(conn)
    worker.process_one(conn, FakeModel())
    with pytest.raises(psycopg.errors.RaiseException, match="immutable"):
        conn.execute("UPDATE drafts SET description = 'x'")


def test_daily_cap_leaves_jobs_waiting(conn, monkeypatch):
    add_call(conn)
    monkeypatch.setattr(worker, "DAILY_RUN_CAP", 0)
    assert worker.process_one(conn, FakeModel()) is None
    assert job_row(conn, 1) == ("ready", 0)


def test_log_lines_cannot_be_forged():
    assert "\n" not in worker._safe("hola\nINFO job 9 saved")
