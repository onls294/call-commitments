# Express pilot: does the app save time?

One session per sales rep, about 35 minutes, two reps. It replaces the one-week pilot planned for 4-8 Jan 2027 (Luis,
17 Dec 2026): it measures less, but it measures something real. With 2 people and 12 timed calls there is no
statistical significance, and the results say so.

## The calls

Seven new fictional calls in `pilot/calls/` (telecom sales: plans, number transfer, installation, invoices), written by
a separate agent with no context. **None of them was used to tune the prompt**: the 20 tuning calls were not used
because prompt v3 was tuned on them, and the app does better there than on new calls (dates 97% against 83%).

- `p00` is a warm-up (untimed): the rep learns the screen on it, and only there may Luis answer questions.
- `p01`-`p06` are timed. Two groups with the same load: p01, p04 and p05 (9 commitments the writer intended) and p02,
  p03 and p06 (9).

## The order (alternating, and swapped between reps)

| # | Rep 1 | Rep 2 |
|---|---|---|
| 0 | p00 in the app (warm-up) | p00 in the app (warm-up) |
| 1 | p01 by hand | p01 in the app |
| 2 | p02 in the app | p02 by hand |
| 3 | p04 by hand | p04 in the app |
| 4 | p03 in the app | p03 by hand |
| 5 | p05 by hand | p05 in the app |
| 6 | p06 in the app | p06 by hand |

So every call is timed once by hand and once in the app, by different people.

## What is timed

- **By hand:** the call opens as plain text on the screen. The rep writes on paper, for each thing someone promised:
  what, who and by when, as she would to follow it up. The clock runs from opening the text until she says "done".
- **In the app:** the call is already processed (`scripts/seed_pilot.py`, before the session). The clock runs from opening
  `/calls/<id>/review` until the last proposal is approved or rejected.
- Reading the call counts in both. The model's processing time does not: in real use it happens while the rep does
  something else.

Nobody helps during the timed calls. Luis writes the times in `pilot/tiempos.csv`.

**How it was actually run (17 Dec, evening):** the reps reviewed the app's proposals on a **plain-text copy** (each
proposal with its task, owner, date, quote and quote check, plus what the model left out), not on the screen. Luis timed
them and wrote down each decision; the decisions were then recorded through the app's own approve and reject code
(`scripts/record_pilot_decisions.py`), marked "registrado por Claude desde la hoja de Luis". So the pilot measures
reviewing the proposals, not the screen. Results: README, "Pilot with two sales reps".

## Three questions at the end, plus two from discovery

1. What commitment was missing?
2. What was extra?
3. Would you use it tomorrow without being asked?
4. How long do you spend searching your notebook on a normal day? (open question from [what I heard](lo-que-oi.md))
5. Looking at `/commitments`: would this help you find what you promised a customer?

## What is reported, with its definition

- minutes per call by hand against in the app (median and total over the 3 calls of each mode, per rep);
- proposals approved unchanged, of all proposals (from the `reviews` table: approved with no `changes`);
- proposals rejected, and commitments the rep wrote by hand that the app did not propose;
- the answers, in her words as Luis wrote them down.

## What it does not say

- It is a usability pilot on fictional calls, not adoption in production.
- By hand here means writing **after reading the transcript**; in real life the rep notes **during** the call.
- Rep 1 is a relative of Luis and the same person as the discovery conversation: a bias, named.
- The app's screens are in English and the reps work in Spanish; a one-page glossary is at hand.
