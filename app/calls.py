"""Upload: call + utterances + job in ONE transaction. Idempotent by (source, external_id) + content hash."""
from dataclasses import dataclass
from datetime import date
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import psycopg

from app import extract
from app.transcript import content_hash, parse_transcript, speakers_of


class ConflictError(Exception):
    """Same (source, external_id) already stored with different content."""


@dataclass
class UploadResult:
    call_id: int
    created: bool


def create_call(conn: psycopg.Connection, *, source: str, external_id: str, transcript: str, call_date: date,
                timezone: str, title: str = "", read_only: bool = False,
                model: str | None = None) -> UploadResult:
    try:
        ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError(f"unknown timezone {timezone!r}") from e
    utterances = parse_transcript(transcript)          # ValueError on a malformed transcript: nothing is stored
    digest = content_hash(utterances)
    model = model or extract.MODEL

    with conn.transaction():
        row = conn.execute(
            """INSERT INTO calls (source, external_id, content_hash, title, call_date, timezone, speakers, raw_text,
                                  read_only)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (source, external_id) DO NOTHING
               RETURNING id""",
            (source, external_id, digest, title, call_date, timezone, speakers_of(utterances), transcript, read_only),
        ).fetchone()
        if row is None:
            # Someone stored this (source, external_id) before (maybe a concurrent request that just committed).
            existing_id, existing_hash = conn.execute(
                "SELECT id, content_hash FROM calls WHERE source = %s AND external_id = %s",
                (source, external_id)).fetchone()
            if existing_hash != digest:
                raise ConflictError(f"call {source}/{external_id} already exists with different content")
            return UploadResult(existing_id, created=False)

        call_id = row[0]
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO utterances (call_id, line_no, start_seconds, speaker, text) VALUES (%s, %s, %s, %s, %s)",
                [(call_id, u.line_no, u.start_seconds, u.speaker, u.text) for u in utterances])
        enqueue(conn, call_id, model)
    return UploadResult(call_id, created=True)


def enqueue(conn: psycopg.Connection, call_id: int, model: str | None = None) -> int | None:
    """Create a job with the current prompt version, unless one is already active for the same call + prompt hash +
    model (double click)."""
    model = model or extract.MODEL
    version = extract.PROMPT_VERSION
    row = conn.execute(
        """INSERT INTO jobs (call_id, prompt_version, prompt_hash, model)
           VALUES (%s, %s, %s, %s)
           ON CONFLICT (call_id, prompt_hash, model) WHERE state IN ('ready', 'running') DO NOTHING
           RETURNING id""",
        (call_id, version, extract.prompt_hash(model, version), model)).fetchone()
    return row[0] if row else None


def call_status(conn: psycopg.Connection, call_id: int) -> dict | None:
    call = conn.execute(
        "SELECT id, source, external_id, title, call_date, timezone, read_only FROM calls WHERE id = %s",
        (call_id,)).fetchone()
    if call is None:
        return None
    job = conn.execute(
        """SELECT id, state, attempts, max_attempts, last_error, prompt_version, model FROM jobs
           WHERE call_id = %s ORDER BY id DESC LIMIT 1""", (call_id,)).fetchone()
    n_lines = conn.execute("SELECT count(*) FROM utterances WHERE call_id = %s", (call_id,)).fetchone()[0]
    n_drafts = conn.execute("SELECT count(*) FROM drafts WHERE call_id = %s", (call_id,)).fetchone()[0]
    return {
        "id": call[0], "source": call[1], "external_id": call[2], "title": call[3],
        "call_date": call[4].isoformat(), "timezone": call[5], "read_only": call[6],
        "utterances": n_lines, "drafts": n_drafts,
        "job": None if job is None else {
            "id": job[0], "state": job[1], "attempts": job[2], "max_attempts": job[3],
            "last_error": job[4], "prompt_version": job[5], "model": job[6]},
    }
