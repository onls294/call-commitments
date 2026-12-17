# Decisions

Why the app is the way it is, in the order the decisions were made. Each one says what was chosen, what it costs, and
what would change it.

## A workflow, not an agent (8 Dec)

Code controls the order, the states and every write; the model only proposes. A wrong proposal costs a reviewer a click,
never a task nobody approved. It would change if the input stopped being one call at a time.

## Code checks the quote and computes the date (8 Dec)

The model copies a quote and the words that say when ("el viernes"). Code checks the quote is really in the transcript
and turns the words into a date from the call date. A model that computes dates is wrong in ways nobody sees; a rule in
code is wrong the same way every time, and a test can pin it.

## A hand-written Postgres queue (9 Dec)

`SKIP LOCKED` + a lease + `lease_id` on every write, instead of a queue service: one database to run, and the duplicate
delivery and the zombie worker are tested against the real database. It would change with more than one worker host.

## The evaluation set (14-17 Dec)

- **30 calls, all written by Claude, all fictional** (Luis, 16 Dec). The plan had 5 rewritten real calls and 10
  role-plays; they were dropped. **The cost: the number measures the app on calls Claude wrote, not on real ones.**
- **Labels proposed by a separate model run** (Claude Sonnet 5.5, given only the labelling guide and one call: not the
  case table, not the file name, nothing from the session that wrote the calls), **reviewed by Luis** (most calls read)
  and accepted as proposed. The extractor is Opus 5.5, so the labeller does not share exactly its mistakes.
- **20 for tuning, 10 held out**, split by Luis (10 short and 10 messy calls for tuning, 5 and 5 held out). The held-out labels are not in
  the public repo until the final run, and a hook stops Claude from opening them.
- **The matching rule was written before any label existed**: ranges that share a line and the same owner; an unclear
  owner never matches.

## Tuning: what changed from v1 to v3 (17 Dec)

Measured on the 20 tuning calls only (`eval/results/`):

| | v1 (×3) | v1 + date fix | v3 (×3) |
|---|---|---|---|
| Detected | 33 of 37, every run | 33 of 37 | 35, 35, 36 of 37 |
| Invented (all on a line labelled tentative) | 3 | 3 | 1 |
| Date right, of detected | 23-24 of 33 | 29 of 33 | 34 of 35, 34 of 35, 35 of 36 |
| Cost per run | USD 0.297 | USD 0.297 | USD 0.323 |

Two kinds of change:
1. **Code (`app/dates.py`)**: weeks are working weeks (Mon-Fri), "a fin de mes" is the last day, "la segunda semana de
   enero" is the week of the 2nd Monday, "este fin de semana", "today", "ahora" and a bare "el 20" are understood.
2. **Prompt v3** adds four rules **the labelling guide already declared** and v1 did not say: conditional promises are
   commitments; "no le prometo nada" takes a promise back; `other` needs a name; a time said by reference ("ese día",
   "el de la otra semana") is copied from where the day is named.

After c27 L7-8 became tentative (guide rule of 17 Dec, below), the same saved v3 predictions score 35, 35 and 36 of 36.

Tuning stopped there on purpose: the remaining misses are label questions (below), and more changes against 20 calls
would fit those 20.

**Said plainly, because it is a leak:** Claude wrote all 30 calls, so it knows what the held-out calls say, though not
their labels. Every code change came from a tuning call or from the guide, and the "fin de mes" fix came from the guide
alone (no tuning label uses it), knowing that held-out calls use phrases like it. The held-out run is the check on that.

## The held-out run (17 Dec)

One run, prompt v3 frozen, launched by Luis: Opus 5.5 found 21 of 22, Haiku 5.5 19 of 22 (paired McNemar p = 0.5, not
a difference the data can show). On the tuning set v3 found 35-36 of 37; the held-out number is in the same range, so
the tuning did not visibly overfit, with the caveat above that Claude wrote the held-out calls. v1 was not run on the
held-out set: "v3 is better than v1" is measured on the tuning calls only.

## Second held-out set: written before it runs (17 Dec, ~02:00)

Luis asked for the difference between the two models to be shown, not just observed. The first held-out run cannot
show it (10 calls: only Opus found 2, only Haiku 0, p = 0.5), and running the same calls again adds no new evidence.
So, fixed **before** any of it exists:
- **Calls:** about 60 new fictional calls, written by three separate agents with no context (not the session that
  tuned the prompt, which never reads them). They live in `data/gold/holdout2/`, out of git until the run.
- **Labels:** proposed by the same no-context model run (`propose_labels --holdout2`), reviewed by Luis.
- **One run**, prompt **v3 frozen**, Opus 5.5 and Haiku 5.5 at the same effort (`low`), launched by Luis.
- **The test:** exact two-sided McNemar on the labelled commitments each model detects, **this set alone**,
  alpha 0.05. Pooling with the first held-out set is reported only as a secondary number.
- **Read either way:** p < 0.05 means the difference is shown on AI-written calls; p >= 0.05 means it is not shown,
  and the README says so. Nothing is re-run to change the answer.

## Second held-out set: the result (17 Dec, ~02:55)

As registered above, one run, this set alone: Opus 5.5 150 of 162, Haiku 5.5 129 of 162; only Opus 22, only Haiku 1;
exact McNemar p ≈ 0.000006. **The difference is shown.** Secondary, pooled with the first held-out set (24 against 1):
p ≈ 0.0000015. Not hidden: on these new calls Opus gets the date right in 124 of 150 (83%), well under the tuning
calls' 34 of 35 and 35 of 36 (97%), so the date fixes fit the 20 tuning calls better than new ones; and 17 invented tasks in 60 calls.
**Decision:** Opus 5.5 stays the extractor. Haiku would cut the cost by about 31 times and lose one commitment in five,
and a missed commitment is the failure a sales rep notices.

## The error I found (17 Dec)

**The date code disagreed with the guide, and the tests agreed with the code.** The guide (14 Dec, before any label)
says "la próxima semana" is Monday to Friday and "a fin de mes" is the last day. The code ran weeks to Sunday and made
"fin de mes" a range from the call date, and `tests/test_dates.py` asserted exactly that, so every test was green. The
evaluation found it: 9-10 of 33 dates wrong on the first baseline; fixing the code alone (no prompt change) took them to 29 of 33. The tests now follow the
guide. **Lesson: a test written from the code checks the code against itself; the check has to come from the rule.**

## Label questions for Luis (17 Dec, not tuned against)

- **c01:** "Con eso cierro la orden" is labelled tentative; by the guide it may be a conditional promise (a commitment).
- **c16:** "Cuando sepas me avisas…" / "Listo": two commitments in the label; the model finds Natalia's, not Felipe's.
- **c19:** "eso ya sería en enero" has no date in the label; the model reads "en enero".
- **c27:** the onboarding session has owner `none`; by the matching rule `none` never matches, so no model can find it.
