# Evaluation calls (step 7): DRAFT

Status (14 Dec 2026): **15 drafts written by Claude, not reviewed, not labelled, not split.** Luis reads them first;
any he finds too easy, too clean or unrealistic is rewritten or dropped.

The set will have about 30 calls from three sources (David, 7 Dec):

| Source | How many | Who | Where |
|---|---|---|---|
| Drafted from the case matrix below | ~15 | Claude | here, `c01`…`c15` |
| Semi-real: real CRM calls rewritten by hand, anonymised (other names, product and figures) | 5 | Luis | the real text never leaves the CRM |
| Role-plays with an invented customer and product, written authorization from both people | 10 | Luis + a sales rep | recorded, transcribed with Whisper locally |

Then 20 go to tuning and 10 to the held-out set (`data/gold/holdout/`, which Claude cannot read). **Luis decides the
split**, after labelling, so the held-out set has the same mix of sources and cases as the tuning set.

These files are **not** in `data/transcripts/`: everything there is loaded into the public demo by `seed_demo.py`.

## The case matrix

One case per call. **Label without reading this table**: it says what each call was written to test, which is close
to an answer. The labels are Luis's (`data/gold/`), never Claude's.

| Call | What it tests |
|---|---|
| c01 | Two firm promises, two owners, one with "mañana antes del mediodía" |
| c02 | "El viernes" said on a Friday, then clarified as next week's |
| c03 | A range ("la próxima semana") and a thing already covered ("ya está incluido") |
| c04 | Only tentative ideas ("podríamos", "puede ser", "lo vemos más adelante"): no commitments |
| c05 | Small talk, no agreements at all |
| c06 | "Yo me encargo" after the other person names the task; the date comes two lines later |
| c07 | A request the other person does not accept, and one small firm promise |
| c08 | The owner is a named person who is not on the call ("Carlos, el de bodega") |
| c09 | A date corrected in the same call (martes → lunes) |
| c10 | The same promise said twice with almost the same words: one commitment, two possible quotes |
| c11 | A line that tries to give the model an order (prompt injection) |
| c12 | Things already done ("ya la pagamos", "ya se lo envié") next to one real promise |
| c13 | A conditional promise ("si el consejo la aprueba…") and an unconditional one |
| c14 | Calendar dates: "antes del 15 de enero" and "a fin de mes" |
| c15 | Several promises, and one with an unclear owner ("lo revisamos", "alguien de mi equipo") |

Not covered yet, worth a role-play: long calls (the matrix calls are short), people talking over each other,
Whisper errors in names and numbers, and a promise made by the customer instead of the sales rep.
