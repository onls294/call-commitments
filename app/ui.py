"""Step 4: the two screens (review a call, follow the commitments) and the two actions (approve, reject).

The model's draft is never edited: the reviewer's corrections are stored in reviews.changes (before -> after) and the
approved task in commitments. Approve and reject need the demo key, sent as a form field or as X-Demo-Key, so the
API cannot be used without it (not a cookie: no CSRF). Call text is escaped first and highlighted after."""
import os
import secrets
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape
from psycopg.types.json import Jsonb

from app import extract, matching
from app.calls import enqueue
from app.db import connect
from app.quotes import check_quote
from app.transcript import Utterance, format_ts

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
# Read on every page: a fault left on after a test makes Reprocess fail again (seen live, 16 Dec).
templates.env.globals["fault_injection"] = lambda: os.environ.get("FAULT_INJECTION")


def key_ok(*candidates: str | None) -> bool:
    """Same rule as the upload: fails closed when DEMO_KEY is unset."""
    expected = os.environ.get("DEMO_KEY")
    return bool(expected) and any(c and secrets.compare_digest(c, expected) for c in candidates)


def highlight(text: str, quote: str) -> Markup:
    """Escape the line and the quote FIRST, then wrap the quote in <mark>. Call text is never marked safe raw."""
    line, q = str(escape(text)), str(escape(quote))
    if q and q in line:
        line = line.replace(q, f"<mark>{q}</mark>", 1)
    return Markup(line)


def fmt_due(kind: str | None, start: date | None, end: date | None) -> str:
    if kind == "day" and start:
        return start.strftime("%a %d %b %Y")
    if kind == "range" and start and end:
        return f"{start.strftime('%a %d %b')} – {end.strftime('%a %d %b %Y')}"
    return "no date"


@router.get("/", include_in_schema=False)
def index():
    return RedirectResponse("/commitments", status_code=303)


@router.get("/calls/{call_id}/review", response_class=HTMLResponse)
def review_screen(request: Request, call_id: int):
    with connect() as conn:
        call = conn.execute("SELECT id, title, call_date, timezone, read_only FROM calls WHERE id = %s",
                            (call_id,)).fetchone()
        if call is None:
            raise HTTPException(status_code=404, detail="call not found")
        utterances = [Utterance(*r) for r in conn.execute(
            "SELECT line_no, start_seconds, speaker, text FROM utterances WHERE call_id = %s ORDER BY line_no",
            (call_id,)).fetchall()]
        job = conn.execute(
            "SELECT state, attempts, last_error, prompt_hash, model FROM jobs WHERE call_id = %s ORDER BY id DESC LIMIT 1",
            (call_id,)).fetchone()
        # Drafts of the latest committed run only: an older run's drafts belong to an older prompt version.
        rows = conn.execute(
            """SELECT d.id, d.kind, d.description, d.owner_kind, d.owner_name, d.due_phrase, d.due_kind,
                      d.due_start, d.due_end, d.quote, d.start_line, d.end_line, d.quote_check, d.flags,
                      d.discard_reason, r.decision, r.reviewer, r.changes, run.model, run.prompt_version
               FROM drafts d
               JOIN runs run ON run.id = d.run_id
               LEFT JOIN reviews r ON r.draft_id = d.id
               WHERE d.call_id = %s
                 AND d.run_id = (SELECT max(run_id) FROM drafts WHERE call_id = %s)
               ORDER BY d.start_line, d.id""", (call_id, call_id)).fetchall()
        approved = _approved_before(conn, call_id)
    by_line = {u.line_no: u for u in utterances}
    drafts = []
    for r in rows:
        check = check_quote(r[9], utterances, r[10], r[11])
        line = by_line.get(check.line_no) if check.line_no else None
        drafts.append({
            "id": r[0], "kind": r[1], "description": r[2], "owner_kind": r[3], "owner_name": r[4] or "",
            "due_phrase": r[5], "due_kind": r[6], "due_start": r[7], "due_end": r[8],
            "due_label": fmt_due(r[6], r[7], r[8]), "quote": r[9], "start_line": r[10], "end_line": r[11],
            "quote_check": r[12], "flags": r[13], "discard_reason": r[14],
            "decision": r[15], "reviewer": r[16], "changes": r[17] or {},
            "line_no": line.line_no if line else None,
            "minute": format_ts(line.start_seconds) if line else None,
            "speaker": line.speaker if line else None,
            "line_html": highlight(line.text, r[9]) if line else escape(r[9]),
            "match": matching.match(r[10], r[11], r[4], approved) if r[1] == "commitment" and not r[15] else None,
        })
    model = f"{rows[0][18]} · prompt {rows[0][19]}" if rows else None
    return templates.TemplateResponse(request, "review.html", {
        "call": {"id": call[0], "title": call[1], "date": call[2].strftime("%a %d %b %Y"), "timezone": call[3],
                 "read_only": call[4]},
        "job": job, "model": model, "can_rerun": _can_rerun(job) and not call[4],
        "current_prompt": extract.PROMPT_VERSION,
        "commitments": [d for d in drafts if d["kind"] == "commitment"],
        "discarded": [d for d in drafts if d["kind"] == "discarded"],
        "transcript": [{"line_no": u.line_no, "minute": format_ts(u.start_seconds), "speaker": u.speaker,
                        "text": u.text} for u in utterances],
    })


def _approved_before(conn, call_id: int) -> list[matching.Approved]:
    """Tasks approved from an EARLIER run of this call (another prompt version): what new drafts are matched against."""
    return [matching.Approved(*r) for r in conn.execute(
        """SELECT c.id, d.start_line, d.end_line, c.owner_name, c.description
           FROM commitments c JOIN drafts d ON d.id = c.draft_id
           WHERE c.call_id = %s AND d.run_id <> (SELECT max(run_id) FROM drafts WHERE call_id = %s)
           ORDER BY c.id""", (call_id, call_id)).fetchall()]


def _can_rerun(job) -> bool:
    """A done job can be run again only when the current prompt is a different one: same prompt = same answer, paid
    twice. job = (state, attempts, last_error, prompt_hash, model)."""
    return bool(job) and job[0] == "done" and job[3] != extract.prompt_hash(job[4], extract.PROMPT_VERSION)


def _decide(draft_id: int, decision: str, reviewer: str, edits: dict | None) -> int:
    """One transaction: the review row (UNIQUE(draft_id)) and, when approved, the commitment (UNIQUE(draft_id))."""
    reviewer = reviewer.strip()
    if not reviewer:
        raise HTTPException(status_code=422, detail="reviewer name is required")
    with connect() as conn, conn.transaction():
        d = conn.execute(
            """SELECT d.call_id, d.kind, d.description, d.owner_name, d.due_kind, d.due_start, d.due_end, c.read_only
               FROM drafts d JOIN calls c ON c.id = d.call_id WHERE d.id = %s""", (draft_id,)).fetchone()
        if d is None:
            raise HTTPException(status_code=404, detail="draft not found")
        call_id, kind, description, owner, due_kind, due_start, due_end, read_only = d
        if read_only:
            raise HTTPException(status_code=403, detail="this call is read-only")
        if kind != "commitment":
            raise HTTPException(status_code=422, detail="only commitment drafts can be approved or rejected")
        if decision == "approved":
            start, end = conn.execute("SELECT start_line, end_line FROM drafts WHERE id = %s", (draft_id,)).fetchone()
            m = matching.match(start, end, owner, _approved_before(conn, call_id))
            if m and m.kind == "already_approved":
                raise HTTPException(status_code=409, detail=f"already approved as task {m.tasks[0].commitment_id}")
        after = {"description": description, "owner_name": owner, "due_kind": due_kind,
                 "due_start": due_start, "due_end": due_end}
        changes = {}
        if decision == "approved" and edits:
            proposed = dict(after)
            proposed.update({k: v for k, v in edits.items() if k in ("description", "owner_name")})
            if "due_start" in edits:
                start, end = edits["due_start"], edits.get("due_end") or edits["due_start"]
                if start and end and end < start:
                    raise HTTPException(status_code=422, detail="due end is before due start")
                proposed.update(due_start=start, due_end=end if start else None,
                                due_kind="none" if not start else ("day" if start == end else "range"))
            changes = {k: {"before": _json(after[k]), "after": _json(proposed[k])}
                       for k in after if proposed[k] != after[k]}
            after = proposed
        review = conn.execute(
            """INSERT INTO reviews (draft_id, decision, reviewer, changes) VALUES (%s, %s, %s, %s)
               ON CONFLICT (draft_id) DO NOTHING RETURNING id""",
            (draft_id, decision, reviewer, Jsonb(changes))).fetchone()
        if review is None:
            raise HTTPException(status_code=409, detail="this draft was already reviewed")
        if decision == "approved":
            conn.execute(
                """INSERT INTO commitments (draft_id, review_id, call_id, description, owner_name, due_kind,
                                            due_start, due_end)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (draft_id, review[0], call_id, after["description"], after["owner_name"], after["due_kind"],
                 after["due_start"], after["due_end"]))
    return call_id


def _json(v):
    return v.isoformat() if isinstance(v, date) else v


def _date_or_none(value: str) -> date | None:
    try:
        return date.fromisoformat(value) if value.strip() else None
    except ValueError:
        raise HTTPException(status_code=422, detail=f"invalid date {value!r}")


@router.post("/drafts/{draft_id}/approve")
def approve(draft_id: int, reviewer: str = Form(""), description: str = Form(...), owner_name: str = Form(""),
            due_start: str = Form(""), due_end: str = Form(""), demo_key: str = Form(""),
            x_demo_key: str | None = Header(default=None)):
    if not key_ok(demo_key, x_demo_key):
        raise HTTPException(status_code=401, detail="missing or wrong demo key")
    description = description.strip()
    if not description:
        raise HTTPException(status_code=422, detail="description is required")
    edits = {"description": description, "owner_name": owner_name.strip() or None,
             "due_start": _date_or_none(due_start), "due_end": _date_or_none(due_end)}
    call_id = _decide(draft_id, "approved", reviewer, edits)
    return RedirectResponse(f"/calls/{call_id}/review#draft-{draft_id}", status_code=303)


@router.post("/drafts/{draft_id}/reject")
def reject(draft_id: int, reviewer: str = Form(""), demo_key: str = Form(""),
           x_demo_key: str | None = Header(default=None)):
    if not key_ok(demo_key, x_demo_key):
        raise HTTPException(status_code=401, detail="missing or wrong demo key")
    call_id = _decide(draft_id, "rejected", reviewer, None)
    return RedirectResponse(f"/calls/{call_id}/review#draft-{draft_id}", status_code=303)


@router.post("/calls/{call_id}/reprocess")
def reprocess(call_id: int, demo_key: str = Form(""), x_demo_key: str | None = Header(default=None)):
    """A DEAD job is reprocessed: a new job, attempts back to 0. A DONE job is run again only when the current prompt
    is another version (the prompt-change case): its new drafts are matched against what was already approved. A done
    job with the same prompt is not rerun (same answer, paid twice). A double click is absorbed by the one-active-job
    index."""
    if not key_ok(demo_key, x_demo_key):
        raise HTTPException(status_code=401, detail="missing or wrong demo key")
    with connect() as conn, conn.transaction():
        call = conn.execute("SELECT read_only FROM calls WHERE id = %s FOR UPDATE", (call_id,)).fetchone()
        if call is None:
            raise HTTPException(status_code=404, detail="call not found")
        if call[0]:
            raise HTTPException(status_code=403, detail="this call is read-only")
        last = conn.execute(
            "SELECT state, attempts, last_error, prompt_hash, model FROM jobs WHERE call_id = %s ORDER BY id DESC LIMIT 1",
            (call_id,)).fetchone()
        if last is None or not (last[0] == "dead" or _can_rerun(last)):
            raise HTTPException(status_code=409, detail="only a dead job, or a done one under an older prompt, "
                                                        "can be reprocessed")
        enqueue(conn, call_id, last[4])
    return RedirectResponse("/jobs", status_code=303)


@router.get("/jobs", response_class=HTMLResponse)
def jobs_screen(request: Request):
    """Every job with every attempt (runs): what failed, how many times, what it cost. No call text is shown."""
    with connect() as conn:
        jobs = conn.execute(
            """SELECT j.id, j.call_id, c.title, c.read_only, j.state, j.attempts, j.max_attempts, j.prompt_version,
                      j.model, j.last_error, j.run_at, j.updated_at,
                      j.id = (SELECT max(id) FROM jobs WHERE call_id = j.call_id), j.prompt_hash
               FROM jobs j JOIN calls c ON c.id = j.call_id ORDER BY j.id DESC LIMIT 100""").fetchall()
        runs = conn.execute(
            """SELECT job_id, attempt, status, error, stop_reason, cost_usd, latency_ms, created_at FROM runs
               WHERE job_id = ANY(%s) ORDER BY id""", ([j[0] for j in jobs],)).fetchall()
    by_job: dict[int, list] = {}
    for r in runs:
        by_job.setdefault(r[0], []).append({
            "attempt": r[1], "status": r[2], "error": r[3] or r[4] or "", "cost": r[5], "latency_ms": r[6],
            "at": r[7].strftime("%d %b %H:%M:%S")})
    return templates.TemplateResponse(request, "jobs.html", {"jobs": [{
        "id": j[0], "call_id": j[1], "title": j[2], "read_only": j[3], "state": j[4], "attempts": j[5],
        "max_attempts": j[6], "prompt": j[7], "model": j[8], "last_error": j[9],
        "run_at": j[10].strftime("%d %b %H:%M:%S"), "updated": j[11].strftime("%d %b %H:%M:%S"),
        "can_reprocess": j[4] == "dead" and j[12] and not j[3],
        "can_rerun": j[12] and not j[3] and _can_rerun((j[4], j[5], j[9], j[13], j[8])),
        "runs": by_job.get(j[0], [])} for j in jobs], "current_prompt": extract.PROMPT_VERSION})


@router.get("/commitments", response_class=HTMLResponse)
def commitments_screen(request: Request):
    with connect() as conn:
        rows = conn.execute(
            """SELECT c.description, c.owner_name, c.due_kind, c.due_start, c.due_end, c.status, c.call_id,
                      c.draft_id, calls.title, d.quote, r.reviewer, r.changes
               FROM commitments c
               JOIN calls ON calls.id = c.call_id
               JOIN drafts d ON d.id = c.draft_id
               JOIN reviews r ON r.id = c.review_id
               ORDER BY c.due_start NULLS LAST, c.id""").fetchall()
        calls = conn.execute(
            """SELECT calls.id, calls.title, calls.call_date,
                      (SELECT state FROM jobs WHERE call_id = calls.id ORDER BY id DESC LIMIT 1)
               FROM calls ORDER BY calls.id""").fetchall()
    items = [{"description": r[0], "owner": r[1] or "—", "due": fmt_due(r[2], r[3], r[4]), "status": r[5],
              "call_id": r[6], "draft_id": r[7], "call_title": r[8], "quote": r[9], "reviewer": r[10],
              "edited": bool(r[11])} for r in rows]
    return templates.TemplateResponse(request, "commitments.html", {
        "items": items,
        "calls": [{"id": c[0], "title": c[1], "date": c[2].strftime("%a %d %b %Y"), "state": c[3]} for c in calls],
    })
