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
| The model times out or returns 429/5xx | Retried with growing backoff (and `retry-after`), up to 4 attempts; then `dead`, shown in `/jobs` with every attempt and a **Reprocess** button. 400s and refusals are not retried |
| The worker dies after the model answered | The lease expires, another worker takes the job, the old write is rejected by `lease_id`; its cost stays in `runs` |
| Two approvals at the same time | `UNIQUE(draft_id)` on reviews and commitments: one task, the second request gets 409 |
| The prompt changes (v1 → v2) | A job runs with the prompt it was queued with. Under a new prompt a done call can be run again: a new job and run, approved tasks untouched. New drafts are matched against them (line ranges that share a line + same owner): a clear match shows as **already approved**, an unclear one as **possible duplicate** and the person decides. Nothing is hidden |

Every attempt is a row in `runs` (tokens, cost, latency, error), so cost per approved commitment counts the failures too.

To see the timeout path without spending anything, start the worker with `FAULT_INJECTION=timeout`: every model call
times out at once and the API is never called. Upload a call, watch it retry and go dead in `/jobs`, restart without
the variable and press Reprocess. An unknown value stops the worker instead of falling back to the real API.

To see the prompt change, start the app with `PROMPT_VERSION=v2` (default `v1`): a call done under v1 offers
**Run again with prompt v2** in `/jobs` and on its review screen. This one calls the API (one run per call). An
unknown version stops the app.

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

## Data and Ley 1581 (Colombia)

A call transcript is personal data: names, what a customer said, and sometimes prices or phone numbers. Under Colombia's
data protection law (Ley 1581 de 2012) it needs the person's prior authorization, and sending it abroad is an
international transfer.

Where an uploaded transcript goes in this app:
- **Anthropic's API** (the model reads the whole text): a transfer outside Colombia;
- **Postgres on Neon** (calls, lines, quotes in drafts) and the web service on **Render**. Log lines never carry call
  text with line breaks, and the jobs page shows errors, never call text;
- any tracing tool added later (Langfuse, PostHog) would be **one more recipient** and has to be listed here first.

So the rules of this demo are:
- **only fictional calls**: no real customer call is uploaded, not even "just to test";
- calls recorded for the evaluation are **role-plays** with an invented customer and product, and **written
  authorization from both people** (their voices are personal data too);
- using real calls would need, before any upload, the customer's authorization (that the call is recorded, transcribed
  and processed by an AI provider abroad), a data-transfer agreement with each provider, and a retention and deletion
  rule. None of that exists here, which is why there are no real calls.

## Status

Steps 1-5 of the plan are done (schema, idempotent upload, hand-written Postgres queue with its tests against a real
database, the two screens, the live demo). Step 6 is under way: the timeout and the prompt change are
built and tested; each failure still has to be reproduced live. Then the evaluation set, hand-labelled before any
prompt tuning: the [labelling guide](docs/labelling-guide.md) and the first [drafted calls](eval/calls/README.md) are
drafts.

Before building more, one discovery conversation: [what I heard](docs/lo-que-oi.md). The pain it found is finding
commitments again, not forgetting them.
