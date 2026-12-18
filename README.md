# From calls to commitments

## The two-minute story

**The user and the pain.** I talked to a telecom saleswoman who manages her own customers. She is a relative of mine,
which is a bias worth naming. She writes notes by hand, in a notebook, about ten minutes per call (her estimate). I
expected to hear that she forgets commitments; she said no: what costs her is **finding** later what she wrote about
each customer. That changed what I measure.

**What I built.** An app that reads the call transcript and proposes the commitments: what, who and by when, each with
the exact quote as evidence. The model proposes; code checks the quote is in the call and computes the date; a person
approves. Approved tasks go to a follow-up list.

**The result.** On 60 new calls, never seen by the session that tuned the prompt, it found 150 of 162 commitments, at
under one US cent per commitment found. Then two sales reps tried it on six fictional calls each: logging a call by
hand took 3:27 on average; reviewing the app's proposals, 3:15. With two people that is **no clear saving**, and I say
so. They approved 13 of 22 proposals without changing anything, and by hand they found no commitment the app had missed.

**What taught me most.** A date that fell on a Sunday ("en dos días hábiles", said on a Friday) passed one rep's review;
the other, writing by hand, put Tuesday. The code counted calendar days; it counts working days now. A person reviewing
does not catch everything, so the code has to be right first. And for a salesperson, a tentative idea ("podríamos pasar
la línea de su hija") is a sales lead she wants to keep.

**What's next.** What the two reps asked for: the screen in Spanish, the list searchable by customer and sorted by date,
and the time of day kept. Then bringing it to where reps already work and, with customers' authorization, real calls.
Today every call is fictional and written by AI.

Upload a call transcript. A background worker asks Claude for the commitments in it, each with its quote and line
range, and **code** checks that the quote really is in the transcript. A person corrects and approves; approved tasks go
to a follow-up list. Tentative ideas ("we could review the budget") are shown as *left out, with the reason*.

It is a **workflow, not an agent**: code controls the order, the states and every write. The model only proposes.

**Live demo:** https://call-commitments.onrender.com (free plan: if it has been idle, the first page takes about a
minute to wake up). Without the demo key you can look at everything and change nothing:
- `/calls/2/review`: a fictional call (Ana, Mon 23 Nov), what the model proposed, the quote highlighted in the
  transcript, and what it left out and why;
- `/commitments`: the follow-up list of approved tasks;
- `/jobs`: every job and every attempt, with its cost, latency and error, including the failures below.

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

| Failure | Answer | How it shows |
|---|---|---|
| The same call arrives twice | `UNIQUE(source, external_id)` + content hash: same text = same id; different text = 409 | In the tests (`test_api_upload.py`, `test_same_job_delivered_twice_gives_one_committed_run`); there is no live switch for it |
| The model times out or returns 429/5xx | Retried with growing backoff (and `retry-after`), up to 4 attempts; then `dead`, shown in `/jobs` with every attempt and a **Reprocess** button. 400s and refusals are not retried | Live, with `FAULT_INJECTION=timeout` |
| The worker dies after the model answered | The lease (4 min) expires, another attempt takes the job and saves once. If the old worker comes back late (a zombie), its write is rejected by `lease_id` and its cost stays in `runs` as `rejected`. The run is written as `pending`, with its cost, as soon as the model answers; if the worker **dies and never comes back**, the next attempt marks it `lost`, so what Anthropic billed stays visible | Live, with `FAULT_INJECTION=crash_after_model` |
| Two approvals at the same time | `UNIQUE(draft_id)` on reviews and commitments: one task, the second request gets 409 | In the tests |
| The prompt changes (v1 → v2) | A job runs with the prompt it was queued with. Under a new prompt a done call can be run again: a new job and run, approved tasks untouched. New drafts are matched against them (line ranges that share a line + same owner): a clear match shows as **already approved**, an unclear one as **possible duplicate** and the person decides. Nothing is hidden | Live, with `PROMPT_VERSION=v2` |

Every attempt that gets an answer or an error back is a row in `runs` (tokens, cost, latency, error), so cost per
approved commitment counts the failures too, including a worker that dies after the answer arrives (row 3, since
17 Dec). The one exception left is a process that dies **while waiting** for the model: no answer reached the app, so
nothing can be written. While `FAULT_INJECTION` is set, every screen says so (Reprocess would meet the same fault).

To see the timeout path without spending anything, start the worker with `FAULT_INJECTION=timeout`: every model call
times out at once and the API is never called. Upload a call, watch it retry and go dead in `/jobs`, restart without
the variable and press Reprocess. An unknown value stops the worker instead of falling back to the real API.

To see the worker die, start it with `FAULT_INJECTION=crash_after_model`: on a job's **first** attempt it calls the
real model and, as soon as the answer arrives, ends the process with `os._exit(1)` before saving. On the live demo the
worker runs inside the web process, so the whole service restarts. When the 4-minute lease expires, attempt 2 takes
the job and saves (later attempts are not crashed, so the variable can stay set). In `/jobs` the job reads
"attempt 2 of 4" with **one** committed run and one set of drafts. It costs two model calls.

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
- the evaluation calls are **all written by Claude**, fictional, with mess on purpose (interruptions, transcription
  errors, promises taken back). There are no role-plays and no rewritten real calls (Luis, 16 Dec). If role-plays are
  added later, they need **written authorization from both people** (their voices are personal data too);
- using real calls would need, before any upload, the customer's authorization (that the call is recorded, transcribed
  and processed by an AI provider abroad), a data-transfer agreement with each provider, and a retention and deletion
  rule. None of that exists here, which is why there are no real calls.

## Reproduced live (16 Dec 2026)

Each step was then checked by a separate read-only agent that only opened the pages (GET) and reported what it saw,
without being told what to expect.

- **Timeout.** With `FAULT_INJECTION=timeout` and `PROMPT_VERSION=v2`, "Run again with prompt v2" on call 3 made job 4:
  four attempts, each "APITimeoutError (injected)", USD 0, then `dead` with a Reprocess button. The waits between
  attempts were about 4, 7 and 11 s: the queue's backoff (2, 4, 8 s) plus the worker's idle polling.
  **Found live:** Reprocess was pressed three more times while the fault was still on, and each press made another
  job that died the same way (jobs 5-7, USD 0). Reprocess does not warn that a fault is still injected.
- **Prompt change.** With the fault removed, Reprocess made job 8 under v2: done in one attempt, USD 0.0157. Both tasks
  approved under v1 (Ana, and Julián with no date) came back as **already approved** (same lines, same owner), with
  nothing to approve, even though v2 worded Ana's task differently. `/commitments` still has two tasks.
- **The worker dies.** With `PROMPT_VERSION=v1` and `FAULT_INJECTION=crash_after_model`, "Run again with prompt v1"
  made job 9. Render's log shows the model call (200 OK), then "job 9 attempt 1: model answered;
  FAULT_INJECTION=crash_after_model kills the process before saving", then the instance restarting. About four minutes
  later attempt 2 saved: `/jobs` shows job 9 **done, attempt 2 of 4, with one committed run** (USD 0.0155) and no row
  for attempt 1, which Anthropic billed but the app never saw. Both tasks came back as already approved; nothing was
  duplicated.
- **Known issue:** after a call is run again, the links in `/commitments` point at the v1 drafts, which the review
  screen no longer shows. The page opens, but not at the card.

## How well it finds commitments

On **30 fictional calls written by Claude** (see [decisions](docs/decisions.md): this measures the app on calls Claude
wrote, not on real calls). Labels proposed by a separate model run (Sonnet 5.5, no context), reviewed by Luis and
accepted as proposed. Matching rule written before any label: line ranges that share a line, and the same owner.

**Tuning set (20 calls, 37 commitments), Opus 5.5.** Two label decisions changed it on 17 Dec: c27 L7-8 became
tentative (36 commitments), then c01 L7 "Con eso cierro la orden" became a conditional commitment (37), both by rules the
guide declares ([decisions](docs/decisions.md)). With the labels and date code of 17 Dec, recomputed from the saved
predictions: **prompt v3, 36, 36 and 37 of 37** detected in three runs, 0 invented; **prompt v4, 37, 37 and 37 of 37**,
0 invented, the date right in 35, 36 and 35 of the detected; USD 0.33 per run of 20 calls. The baseline v1 found 33 of 37
(before both decisions), invented 3 and got 23-24 dates right. How it got there, and the errors the evaluation found in
the date code: [decisions](docs/decisions.md).

**Held-out set (10 calls, 22 commitments), one run on 17 Dec 2026, prompt v3 frozen, launched by Luis:**

| Model | Detected (95% interval) | Missed | Invented | Date right, of detected | Cost of the 10 calls | Per commitment found |
|---|---|---|---|---|---|---|
| Claude Opus 5.5 (effort low) | **21 of 22** (0.78-0.99) | 1 | 2 (1 a tentative taken as firm) | 19 of 21 | USD 0.1606 | USD 0.0076 |
| Claude Haiku 5.5 (effort low) | **19 of 22** (0.67-0.95) | 3 | 2 (0 tentative) | 17 of 19 | USD 0.0048 | USD 0.0003 |

Paired, on the same 22 commitments: both found 19, only Opus 2, only Haiku 0, neither 1 (exact McNemar p = 0.5): with 10
calls the difference was not established. So a second held-out set was written and its test fixed in advance
([decisions](docs/decisions.md)).

**Second held-out set (60 new calls, 162 commitments), one run on 17 Dec 2026, prompt v3 frozen, launched by Luis.** The
calls were written by three separate agents with no context; the session that tuned the prompt never read them. Labels
proposed by the same no-context model run and reviewed by Luis (all 60 read).

| Model | Detected (95% interval) | Missed | Invented | Date right, of detected | Cost of the 60 calls | Per commitment found |
|---|---|---|---|---|---|---|
| Claude Opus 5.5 (effort low) | **150 of 162** (0.88-0.96) | 12 | 17 (10 tentatives taken as firm) | 124 of 150 | USD 1.2557 | USD 0.0084 |
| Claude Haiku 5.5 (effort low) | **129 of 162** (0.73-0.85) | 33 | 22 (8 tentatives) | 99 of 129 | USD 0.0402 | USD 0.0003 |

Paired: both found 128, **only Opus 22, only Haiku 1**, neither 11. **Exact McNemar p ≈ 0.000006: the difference is shown**
(on AI-written calls). Haiku costs about 31 times less but misses about one commitment in five; Opus misses about one in
thirteen. Totals only: `eval/results/20261217-065923-holdout2-v3.json`.

**What the second set also showed:** dates. Opus got the date right in 124 of 150 here, against 34 of 35 and 35 of 36 (97%) on the
tuning calls: the date work done on 20 calls did not carry over fully. And 17 invented tasks in 60 calls (10 of them a
tentative taken as firm). The held-out files keep totals only, so those misses cannot be read one by one; the next
step was a set built to look at them.

**Diagnostic set (20 new calls, 60 commitments), 17 Dec.** Written by a separate agent with no context to stress the two
weak spots (dates said in many ways; tentative against firm). **Its labels were proposed by the no-context model run and
not reviewed by a person**, so it is for finding errors, not for headline numbers. Prompt v3 with the old date code: 59
of 60 detected, 3 invented, the date right in 53 of 59. **Every date miss was in the code, not the model:** the phrase
was copied right and computed wrong ("el viernes 20" went to the next Friday, "entre el 10 y el 12" became one day, "el
primer día hábil del mes", "en un rato" and, from the pilot, "en dos días hábiles", "mañana en la mañana" and "antes del
quince"). Fixed with tests. Of the 3 invented, one was a meeting both sides agreed to hold, a rule the guide added after
v3 was frozen; prompt v4 adds it. The other two are label disagreements. **v4 with the new date code: 59 of 60, 1
invented, the date right in 58 of 59** (USD 0.43). The held-out sets were **not** run again: their numbers above stay
those of v3 and the old date code, so they remain clean. The live demo runs v3.

**The judge** (`eval/judge.py`: do these lines support this task?) agreed with Luis's tuning labels in **58 of 64**
checks (each labelled task on its own lines, and moved onto another task's lines). Five of the six misses were the judge
saying "not supported" because it sees only the task's lines, without the context before them ("él mismo la recoge ese
día"). It is **not trusted yet, and no number in this README depends on it**.

## Pilot with two sales reps (17 Dec 2026)

Protocol: [docs/pilot.md](docs/pilot.md). Two telecom sales reps (one is a relative of mine, the same person as the
discovery conversation; the other a friend of hers, also in telecom sales, for about six years), six new fictional telecom calls
each, timed by me. Each logged three calls by hand (writing what, who and when) and reviewed the app's proposals for the
other three; every call was done both ways, by different reps. **They reviewed the proposals on a plain-text copy, not
on the screen** (a printout of what the app proposed, with the quote, owner, date and what it left out); I wrote their
decisions down, and they were then recorded through the app's own approve and reject code, marked
"registrado por Claude desde la hoja de Luis". The proposals were made before the sessions with **prompt v1, not v3**: Render
was on v1, most likely left over from the failure tests of 16 Dec, and I only saw it on 18 Dec, on each call's review page. So the pilot
measures v1; the held-out numbers above are v3.

| | By hand (3 calls each) | Reviewing the app's proposals (3 each) |
|---|---|---|
| Rep 1 | 3:38 per call on average (10:55 in all) | 3:17 (9:50) |
| Rep 2 | 3:15 (9:45) | 3:13 (9:40) |
| **Both, 12 calls** | **3:27** | **3:15** |

- **Time:** about 12 seconds less per call (6%). On the same call done both ways, the app was faster in 5 of 6, mostly
  by 5-10 seconds, and the gap is the size of the difference between the two reps. **With 2 people and 12 calls there
  is no demonstrated saving.** By hand here means writing after reading the transcript; in her real work she notes during
  the call.
- **Proposals (22):** 13 approved unchanged, 6 approved with changes, 3 rejected. Changes: 3 dates the app had left
  empty (2 were the date-code errors above, now fixed), 2 times of day added to the task ("después de las 10", "en la
  tarde": the app keeps the day, not the hour), 1 owner.
- **A date error passed the review:** "en dos días hábiles" on a Friday gave Sunday the 13th; rep 1 approved it, rep 2
  wrote Tuesday the 15th by hand. Fixed in the code.
- **By hand they found no commitment the app had missed.** What they wrote in addition were 5 **sales leads** nobody
  promised (the daughter's line, a card-reader connection, TV, a cheaper plan, a phone model): the app lists them under
  "left out" as tentative. Rep 1: "eso yo lo anoto, porque es venta".
- **What the customer promises is read two ways:** rep 1 rejected "the son opens the door" and "he pays at the end of
  the month" ("eso es del cliente, no mío"); rep 2 wrote both by hand.
- **What they asked for:** rep 1, the screen in Spanish ("así me toca adivinar algunas palabras") and searching by
  customer name; rep 2, the list by date, today first. Time spent searching the notebook: "como media hora al día" (rep
  1), "unos 15 o 20 minutos" (rep 2). Would they use it tomorrow? Rep 1: "si estuviera en español, sí"; rep 2: "sí, es
  más rápido que el cuaderno si ya viene hecho".

Raw data: `pilot/tiempos.csv` and `pilot/decisiones.csv`. It is a usability pilot on fictional calls, not adoption.

## Cost

One call through the model (Claude Opus 5.5, effort `low`, Ana's call) cost **USD 0.0155** (jobs 2 and 3, 12 Dec 2026,
from the `runs` table shown in `/jobs`). A daily cap (`DAILY_RUN_CAP`, 40 model calls, every attempt counted) stops a
loop from spending: past it, jobs wait in `ready` until the next day. The web service is on Render's free plan.

## Status (v1.0, 17 Dec 2026)

Done: steps 1-9 of the plan. Schema, idempotent upload, a hand-written Postgres queue tested against a real database,
the two screens, the live demo, the failures above (three reproduced live, the duplicate delivery shown by its tests),
the evaluation (tuning, two held-out sets, a diagnostic set), and a one-session pilot with two sales reps.

Not done, and not claimed:
- **How well it finds commitments on real calls.** Every call here was written by AI. Real calls need the customers'
  authorization first (see Data and Ley 1581).
- **That it saves time.** The pilot shows no clear saving with two people; a longer pilot, on the screen and in Spanish,
  is the next measure.
- **The judge** is written and measured (58 of 64) but not trusted.
- **Known issues:** the screens are in English; times of day are not kept; after a call is run again, the links in
  `/commitments` point at the older drafts.

Before building more, one discovery conversation: [what I heard](docs/lo-que-oi.md). The pain it found is finding
commitments again, not forgetting them.
