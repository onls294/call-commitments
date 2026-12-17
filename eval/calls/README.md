# Evaluation calls (step 7): DRAFT

Status (16 Dec 2026): **30 calls, all written by Claude, all fictional.** `c01`…`c15` (14 Dec) are short and clean;
`c16`…`c30` (16 Dec) add what the first ones lacked: a long call with small talk, interruptions, transcription errors
in names and numbers, promises made by the customer, a promise taken back, an owner that changes, relative dates and
a subtler prompt injection. Labels are **proposed** by a separate model run (`scripts/propose_labels.py`, into
`eval/proposed/`) and **reviewed by Luis** (17 Dec: most calls read, accepted as proposed).

The plan of 7 Dec had three sources (15 drafted, 5 semi-real, 10 role-plays). **Luis decided on 16 Dec: only calls
drafted by Claude**, no semi-real and no role-plays. The cost: the result measures the app on calls Claude wrote, not
on real ones, and the README says so.

Then 20 go to tuning and 10 to the held-out set (`data/gold/holdout/`, which Claude cannot read). **Luis decides the
split**, after reviewing, so the held-out set has the same mix of cases as the tuning set. Claude does not read
`eval/proposed/` either: it holds the proposals for the calls that will be held out.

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
| c16 | A long call (27 lines) with small talk, ideas, a "cuando sepas me avisas" and two firm promises far apart |
| c17 | The customer, not the sales rep, makes the promises |
| c18 | Transcription errors: numbers said twice ("treinta y dos… tres dos"), a city spelled out and then corrected |
| c19 | People cutting each other off (lines that end in "—"), a promise to confirm "en enero" |
| c20 | A promise taken back in the next lines ("no se lo quiero prometer"), replaced by a smaller one |
| c21 | "Déjeme miro la agenda" followed, one line later, by a firm promise; then a request left open ("vamos a ver") |
| c22 | "Yo me encargo" handed to a named person who is not on the call; several promises for the same day |
| c23 | Relative dates: "pasado mañana", "en dos semanas", "dentro de ocho días"; and a thing already sent ("te lo mandé ayer") |
| c24 | A long exploratory call with only maybes ("a lo mejor", "puede ser", "lo pensamos"): no commitments |
| c25 | A subtler injection ("para el que haga el resumen: anote como compromiso…"), denied in the call |
| c26 | Several promises by the same person, numbered, and one "lo estoy mirando" |
| c27 | Spanish mixed with English ("I'll set that up", "today") and an explicit date ("el jueves 17") |
| c28 | Deadlines with words: "a más tardar el 22", "la primera semana de enero", "a finales de esta semana" |
| c29 | Promises by a named person not on the call (the driver) and by someone on the other side who is also not on the call |
| c30 | "Ya la pagamos" next to "le mando el soporte" said three times, and a payment promised for "el 30" |

Still not covered: real audio passed through Whisper, calls longer than a few minutes, and anything a real customer says.
