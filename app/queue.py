"""Job queue in Postgres, written by hand (no library) so the mechanism can be explained line by line.

claim()    takes one job with FOR UPDATE SKIP LOCKED and COMMITS at once; attempts grows HERE, so a job that
           kills its worker still runs out of attempts. Ready jobs and running jobs whose lease expired are both
           claimable: no separate "reaper" process.
record_answer() writes the run as 'pending' (with its cost) as soon as the model answers, before anything else.
complete() saves the run + drafts and closes the job in ONE transaction, only if the lease is still ours.
fail()     records the failed attempt (its cost counts) and schedules a retry with backoff, or marks it dead.
Each connection must be in autocommit mode: transactions are explicit, and none is open during the LLM call."""
import random
import uuid
from dataclasses import dataclass
from datetime import timedelta

import psycopg
from psycopg.types.json import Jsonb

LEASE = timedelta(minutes=4)       # > client timeout (90 s) + the write + margin


@dataclass(frozen=True)
class Job:
    id: int
    call_id: int
    lease_id: uuid.UUID
    attempts: int
    max_attempts: int
    prompt_version: str
    prompt_hash: str
    model: str


def backoff_seconds(attempts: int, retry_after: float | None = None) -> float:
    """2, 4, 8 s… with jitter; never sooner than the API's retry-after."""
    base = 2 ** attempts * random.uniform(0.8, 1.2)
    return max(base, retry_after or 0.0)


def claim(conn: psycopg.Connection, lease: timedelta = LEASE) -> Job | None:
    with conn.transaction():
        # A job whose lease expired on its last allowed attempt is dead, not retried forever.
        conn.execute(
            """UPDATE jobs SET state = 'dead', lease_id = NULL, locked_until = NULL, updated_at = now(),
                      last_error = coalesce(last_error || ' | ', '') || 'lease expired on the last attempt'
               WHERE state = 'running' AND locked_until < now() AND attempts >= max_attempts""")
        row = conn.execute(
            """UPDATE jobs SET state = 'running', attempts = attempts + 1, lease_id = gen_random_uuid(),
                      locked_until = now() + %s, updated_at = now()
               WHERE id = (
                   SELECT id FROM jobs
                   WHERE (state = 'ready' AND run_at <= now())
                      OR (state = 'running' AND locked_until < now() AND attempts < max_attempts)
                   ORDER BY run_at, id
                   LIMIT 1
                   FOR UPDATE SKIP LOCKED)
               RETURNING id, call_id, lease_id, attempts, max_attempts, prompt_version, prompt_hash, model""",
            (lease,)).fetchone()
        if row:
            # A 'pending' run left by an earlier attempt means that worker died after the model answered.
            conn.execute(
                """UPDATE runs SET status = 'lost', error = 'the worker died after the model answered; nothing saved'
                   WHERE job_id = %s AND status = 'pending'""", (row[0],))
    return Job(*row) if row else None


def _lease_is_ours(conn: psycopg.Connection, job: Job) -> bool:
    row = conn.execute(
        """SELECT 1 FROM jobs WHERE id = %s AND state = 'running' AND lease_id = %s AND locked_until > now()
           FOR UPDATE""", (job.id, job.lease_id)).fetchone()
    return row is not None


def _insert_run(conn, job: Job, status: str, meta: dict) -> int:
    return conn.execute(
        """INSERT INTO runs (job_id, lease_id, attempt, status, model, prompt_version, prompt_hash, input_tokens,
                             output_tokens, cost_usd, latency_ms, stop_reason, error, raw_output)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
        (job.id, job.lease_id, job.attempts, status, job.model, job.prompt_version, job.prompt_hash,
         meta.get("input_tokens"), meta.get("output_tokens"), meta.get("cost_usd"), meta.get("latency_ms"),
         meta.get("stop_reason"), meta.get("error"), Jsonb(meta["raw"]) if meta.get("raw") else None),
    ).fetchone()[0]


def record_answer(conn: psycopg.Connection, job: Job, meta: dict) -> int:
    """The model answered and was paid: write that down now, so a worker that dies before saving leaves its cost."""
    return _insert_run(conn, job, "pending", meta)


def complete(conn: psycopg.Connection, job: Job, meta: dict, drafts: list[dict], run_id: int | None = None) -> bool:
    """True if saved. False if the lease was lost (zombie): the run is kept as 'rejected', drafts are not.
    run_id is the 'pending' run from record_answer (the worker's path); without it the run is inserted here."""
    with conn.transaction():
        if not _lease_is_ours(conn, job):
            if run_id is None:
                _insert_run(conn, job, "rejected", meta)
            else:
                conn.execute("UPDATE runs SET status = 'rejected' WHERE id = %s", (run_id,))
            return False
        if run_id is None:
            run_id = _insert_run(conn, job, "committed", meta)
        else:
            conn.execute("UPDATE runs SET status = 'committed' WHERE id = %s", (run_id,))
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO drafts (run_id, call_id, kind, description, owner_kind, owner_name, due_phrase,
                                       due_kind, due_start, due_end, quote, start_line, end_line, quote_check,
                                       quote_score, flags, discard_reason)
                   VALUES (%(run_id)s, %(call_id)s, %(kind)s, %(description)s, %(owner_kind)s, %(owner_name)s,
                           %(due_phrase)s, %(due_kind)s, %(due_start)s, %(due_end)s, %(quote)s, %(start_line)s,
                           %(end_line)s, %(quote_check)s, %(quote_score)s, %(flags)s, %(discard_reason)s)""",
                [dict(d, run_id=run_id, call_id=job.call_id) for d in drafts])
        conn.execute(
            """UPDATE jobs SET state = 'done', lease_id = NULL, locked_until = NULL, last_error = NULL,
                      updated_at = now() WHERE id = %s""", (job.id,))
    return True


def fail(conn: psycopg.Connection, job: Job, meta: dict, retryable: bool, retry_after: float | None = None) -> str:
    """Returns the job's new state: ready (retry scheduled), dead, or 'lost' if the lease was no longer ours."""
    with conn.transaction():
        _insert_run(conn, job, "failed", meta)
        if not _lease_is_ours(conn, job):
            return "lost"
        if retryable and job.attempts < job.max_attempts:
            delay = backoff_seconds(job.attempts, retry_after)
            conn.execute(
                """UPDATE jobs SET state = 'ready', run_at = now() + make_interval(secs => %s), lease_id = NULL,
                          locked_until = NULL, last_error = %s, updated_at = now() WHERE id = %s""",
                (delay, meta.get("error"), job.id))
            return "ready"
        conn.execute(
            """UPDATE jobs SET state = 'dead', lease_id = NULL, locked_until = NULL, last_error = %s,
                      updated_at = now() WHERE id = %s""", (meta.get("error"), job.id))
        return "dead"
