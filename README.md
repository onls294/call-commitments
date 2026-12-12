# From calls to commitments

Upload a call transcript. A background worker asks Claude for the commitments in it, each with its quote and line
range, and **code** checks that the quote really is in the transcript. A person corrects and approves; approved tasks go
to a follow-up list. Tentative ideas ("we could review the budget") are shown as *left out, with the reason*.

It is a **workflow, not an agent**: code controls the order, the states and every write. The model only proposes.

```
Browser ──► FastAPI (API + 2 screens) ──► PostgreSQL (Neon)
                                            calls · utterances · jobs · runs · drafts · reviews · commitments
Worker (thread in the web process) ── claims a job (SKIP LOCKED + lease)
   └─► Claude (structured output) ─► check quote + fields in code ─► compute the date in code ─► save run + drafts
```

## The one-minute demo

Ana's call (Mon 23 Nov): the app proposes **"Enviar el informe" · Ana · Fri 27 Nov**, quoting the line at 03:02, and
leaves "Podríamos revisar el presupuesto" out as a tentative idea. The reviewer corrects a field and approves; the task
appears in `/commitments`. The model's draft is never edited: the correction is stored next to it (before → after).

## What can go wrong, and what the code does

| Failure | Answer |
|---|---|
| The same call arrives twice | `UNIQUE(source, external_id)` + content hash: same text = same id; different text = 409 |
| The model times out or returns 429/5xx | Retried with growing backoff (and `retry-after`), up to 4 attempts; then `dead` and visible. 400s and refusals are not retried |
| The worker dies after the model answered | The lease expires, another worker takes the job, the old write is rejected by `lease_id`; its cost stays in `runs` |
| Two approvals at the same time | `UNIQUE(draft_id)` on reviews and commitments: one task, the second request gets 409 |

Every attempt is a row in `runs` (tokens, cost, latency, error), so cost per approved commitment counts the failures too.

## Run it

```
python -m venv .venv && .venv/Scripts/pip install -r requirements-dev.txt
cp .env.example .env.local          # DATABASE_URL, ANTHROPIC_API_KEY, DEMO_KEY
python scripts/migrate.py && python scripts/seed_demo.py
WORKER_MODE=embedded uvicorn app.main:app --workers 1
pytest                              # DB tests run against a separate Neon branch (TEST_DATABASE_URL in .env.test)
```

Writes (upload, approve, reject) need the demo key (`X-Demo-Key` header or the form field). With `DEMO_KEY` unset,
nothing can be written.

On the live demo, call 2 is preloaded **read-only**: anyone can open `/calls/2/review` without the key, and nothing on it
can be approved or rejected, not even with the key. Call 3 is the same call, open for the reviewer flow.
`python scripts/seed_demo.py --reset` puts both back to their initial state.

## Data

The demo uses **fictional calls only**. Real customer calls would need the customer's authorization before upload and
a data-transfer agreement: sending them to an LLM API is an international transfer of personal data (Colombia,
Ley 1581 de 2012).

## Status

Steps 1-4 of the plan are done (schema, idempotent upload, hand-written Postgres queue with its tests against a real
database, the two screens). Next: the evaluation set (hand-labelled before any prompt tuning) and the failure views.
