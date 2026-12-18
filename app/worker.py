"""The worker: claim a job, ask the model with NO transaction open, check every proposal in code, save.

A failed job (timeout, 429, refusal, truncated output) is retried or killed. A doubtful draft (fuzzy quote, owner
outside the call, vague date) is never retried: it is saved with flags for the reviewer."""
import logging
import os
import threading
from datetime import date

import psycopg

from app import dates, extract, queue
from app.db import connect
from app.quotes import check_quote
from app.transcript import Utterance

log = logging.getLogger("worker")
_die = os._exit                       # the process ends at once: no cleanup, no write (tests replace it)
DAILY_RUN_CAP = int(os.environ.get("DAILY_RUN_CAP", "40"))   # model calls per day, all attempts counted


def _safe(text: str) -> str:
    """Log lines never carry raw call text with line breaks (log injection, CWE-117)."""
    return text.replace("\r", "\\r").replace("\n", "\\n")[:300]


def load_call(conn: psycopg.Connection, call_id: int) -> tuple[date, str, list[str], list[Utterance]]:
    call_date, tz, speakers = conn.execute(
        "SELECT call_date, timezone, speakers FROM calls WHERE id = %s", (call_id,)).fetchone()
    rows = conn.execute(
        "SELECT line_no, start_seconds, speaker, text FROM utterances WHERE call_id = %s ORDER BY line_no",
        (call_id,)).fetchall()
    return call_date, tz, speakers, [Utterance(*r) for r in rows]


def build_drafts(result: extract.LLMResult, call_date: date, speakers: list[str],
                 utterances: list[Utterance]) -> list[dict]:
    n = len(utterances)
    drafts = []
    items = [("commitment", c) for c in result.extraction.commitments] + \
            [("discarded", d) for d in result.extraction.discarded]
    for kind, item in items:
        flags: list[str] = []
        start, end = item.start_line, item.end_line
        if not (1 <= start <= end <= n):
            flags.append("invalid_range")
            start, end = 1, n
        check = check_quote(item.quote, utterances, start, end)
        if check.result == "fuzzy":
            flags.append("fuzzy_quote")
        if check.result == "not_found":
            flags.append("quote_not_found")
        elif not check.in_range:
            flags.append("quote_outside_range")
            start, end = min(start, check.line_no), max(end, check.line_no)
        draft = {"kind": kind, "quote": item.quote, "start_line": start, "end_line": end,
                 "quote_check": check.result, "quote_score": check.score, "description": "",
                 "owner_kind": None, "owner_name": None, "due_phrase": None, "due_kind": None,
                 "due_start": None, "due_end": None, "discard_reason": None}
        if kind == "discarded":
            draft["description"] = item.reason
            draft["discard_reason"] = item.reason
        else:
            owner_kind, owner = item.owner_kind, (item.owner_name or "").strip() or None
            if owner_kind == "speaker" and owner not in speakers:
                flags.append("ambiguous_owner")          # the model named someone outside the closed list
                owner_kind = "other" if owner else "none"
            elif owner_kind in ("other", "none"):
                flags.append("ambiguous_owner")
            due = dates.resolve(item.due_phrase, call_date)
            if due.vague:
                flags.append("vague_date")
            draft.update(description=item.description, owner_kind=owner_kind,
                         owner_name=owner if owner_kind != "none" else None, due_phrase=item.due_phrase,
                         due_kind=due.kind, due_start=due.start, due_end=due.end)
        draft["flags"] = flags
        drafts.append(draft)
    return drafts


def runs_today(conn: psycopg.Connection) -> int:
    return conn.execute("SELECT count(*) FROM runs WHERE created_at >= date_trunc('day', now())").fetchone()[0]


def process_one(conn: psycopg.Connection, extractor) -> str | None:
    """Claim and process one job. Returns what happened, or None if there was nothing to do."""
    if runs_today(conn) >= DAILY_RUN_CAP:
        return None                                  # jobs stay 'ready' and visible until tomorrow
    job = queue.claim(conn)
    if job is None:
        return None
    call_date, tz, speakers, utterances = load_call(conn, job.call_id)
    # The transaction of claim() is already committed: nothing is held open while the model thinks.
    try:
        result = extractor(call_date, tz, speakers, utterances, prompt_version=job.prompt_version)
    except extract.RetryableError as e:
        meta = {"error": str(e), "input_tokens": e.usage[0], "output_tokens": e.usage[1],
                "cost_usd": extract.cost_usd(job.model, *e.usage)}
        state = queue.fail(conn, job, meta, retryable=True, retry_after=e.retry_after)
        log.warning("job %s attempt %s retryable error: %s -> %s", job.id, job.attempts, _safe(str(e)), state)
        return f"failed:{state}"
    except extract.FatalError as e:
        meta = {"error": str(e), "stop_reason": e.stop_reason, "input_tokens": e.usage[0],
                "output_tokens": e.usage[1], "cost_usd": extract.cost_usd(job.model, *e.usage)}
        state = queue.fail(conn, job, meta, retryable=False)
        log.warning("job %s fatal error: %s -> %s", job.id, _safe(str(e)), state)
        return f"failed:{state}"
    meta = {"input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
            "cost_usd": extract.cost_usd(job.model, result.input_tokens, result.output_tokens),
            "latency_ms": result.latency_ms, "stop_reason": result.stop_reason, "raw": result.raw}
    run_id = queue.record_answer(conn, job, meta)     # its cost is on record even if the process dies next
    if os.environ.get("FAULT_INJECTION") == "crash_after_model" and job.attempts == 1:
        # Step 6: the model answered (and was paid), and the process dies before saving anything. Only on the first
        # attempt: after the restart the lease expires, attempt 2 saves, and nothing is duplicated.
        log.warning("job %s attempt 1: model answered; FAULT_INJECTION=crash_after_model kills the process before "
                    "saving", job.id)
        _die(1)
    drafts = build_drafts(result, call_date, speakers, utterances)
    saved = queue.complete(conn, job, meta, drafts, run_id=run_id)
    log.info("job %s %s: %d drafts", job.id, "saved" if saved else "REJECTED (lease lost)", len(drafts))
    return "done" if saved else "rejected"


def run_forever(stop: threading.Event, extractor=None) -> None:
    """Polls with backoff when idle (1 s up to 30 s) instead of asking Neon every second."""
    extractor = extractor or extract.make_extractor()
    idle = 1.0
    while not stop.is_set():
        try:
            with connect(autocommit=True) as conn:
                while not stop.is_set():
                    outcome = process_one(conn, extractor)
                    if outcome is None:
                        stop.wait(idle)
                        idle = min(idle * 2, 30.0)
                    else:
                        idle = 1.0
        except psycopg.OperationalError as e:      # Neon suspended or network blip: reconnect after a pause
            log.warning("database connection lost: %s", _safe(str(e)))
            stop.wait(idle)
            idle = min(idle * 2, 30.0)
        except Exception:
            # Anything else (e.g. no API credentials): log it and keep the thread alive. Embedded in the web
            # process, a dead worker thread would be invisible. The claimed job comes back when its lease expires.
            log.exception("worker error; retrying in %.0f s", max(idle, 30.0))
            stop.wait(max(idle, 30.0))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    run_forever(threading.Event())
