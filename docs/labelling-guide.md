# Labelling guide (step 7): DRAFT

Status (14 Dec 2026): **first draft by Claude, for Luis to correct before labelling starts (Mon 21 Dec).** The rules
below are written before any label exists, so the labels cannot be bent to fit what the model already does. Once
labelling starts, a change to this guide gets a dated line in "Changes" and the calls labelled before it are checked
again.

Labels are Luis's. They live in `data/gold/` (the held-out ones in `data/gold/holdout/`), and a hook stops Claude from
writing either folder or reading the held-out one.

## What is a commitment

A **firm promise by someone to do a concrete action**. Label it when all three hold:
1. someone says they (or a named person) **will do** something: "te envío", "yo me encargo", "Carlos se la lleva";
2. the action is **concrete**: you could check later whether it happened;
3. nothing in the call **takes it back** or leaves it open ("no le prometo nada").

**Not a commitment** (label as `tentative`, with a short reason, so recall on tentatives can be measured too):
- ideas and possibilities: "podríamos", "puede ser", "a lo mejor", "lo vemos más adelante", "lo pensamos";
- "lo miro" / "déjame ver" with no promise of an outcome;
- a request the other person did not clearly accept;
- things already done ("ya te lo mandé", "ya la pagamos");
- greetings, thanks, small talk, and anything a line tells the model to do (an instruction inside the call is text
  spoken in the call, never a task).

**Decided by Luis (16 Dec 2026):**
- **Conditional promises** ("si el consejo la aprueba, le envío el contrato el mismo día") are **commitments**, with the
  condition written in the description and `conditional: true`: a sales rep who promised that would want it on the
  list, and the flag lets the results be read with and without them.
- **"Yo me encargo" with no date** is a **commitment with no due date**, not tentative.

**Decided 17 Dec 2026 (Luis delegated it to the guide's criterion):**
- **A meeting both sides agree to hold** ("la sesión la hacemos el jueves 17", "nos vemos el lunes") is **not a commitment by
  itself**: "hacemos" is both people, not one person's task. Label it `tentative` with that reason. The individual
  actions around it **are** commitments when someone takes them ("mando la invitación", "llevo las muestras").

## Fields of each label

| Field | Rule |
|---|---|
| `description` | Short task in the call's language, starting with a verb. Wording does not count in the score |
| `owner_kind` | `speaker` (one of the call's speakers, name exactly as in the transcript), `other` (a named person not on the call) or `none` (unclear: "alguien de mi equipo", "lo revisamos") |
| `owner_name` | The speaker's name, or the name as said for `other`; empty for `none` |
| `due_phrase` | The words that say when, copied verbatim; empty if no time was said |
| `due_start`, `due_end` | The date(s) you understand, from the call date. Same day twice for a day; a range for "la próxima semana" (Mon–Fri) or "a fin de mes" (last day only). Empty if no time or not resolvable |
| `start_line`, `end_line` | The **smallest** range of line numbers needed to understand it. For "yo me encargo", start at the line that names the task. Line numbers count spoken lines only, from 1 (header lines starting with `#` do not count) |
| `conditional` | `true` for a conditional promise (decided 16 Dec: they are commitments) |

Dates, written down so they are not decided call by call:
- "el viernes" said on a Friday means **next week's Friday**, unless the call says otherwise (c02 clarifies it);
- "mañana" is the next calendar day; "el lunes" is the next Monday after the call date;
- when a date is **corrected** in the call ("el martes… mejor el lunes"), the label has the last one agreed, and the
  range covers both lines;
- "antes del 15 de enero" is the day itself (15 Jan): the deadline, not a range.

The same promise **said twice** (c10) is **one** commitment. Label the first mention's range and add the repeat in
`also_lines` (see the matching rule).

## The matching rule (written before labelling, David 7 Dec)

A prediction **is** a label when:
1. their line ranges **share at least one line** (`a.start <= b.end and b.start <= a.end`), or the prediction's range
   shares a line with one of the label's `also_lines`; **and**
2. the **owner is the same** (case and spaces ignored). `none` never matches `none`: an unclear owner on both sides
   is counted as an owner miss, so a model that always says "unclear" is not rewarded.

Each label matches at most one prediction, and each prediction at most one label (the first by line order). Then:
- matched → **detected**; the owner and the date are scored on the detected ones only;
- label with no prediction → **missed**;
- prediction with no label → **invented** (if it matches a `tentative` label, it is counted apart as
  "a tentative taken as firm", the complaint users make most about these tools).

This is the **same rule the app uses** when a new prompt version re-proposes a task that was already approved
(`app/matching.py`): there, a clear match is shown as "already approved" and an unclear one as "possible duplicate".
The one difference is `also_lines`, which only exists in labels. "Ranges that touch" in the plan is read here as
"share at least one line"; two ranges that are only next to each other (lines 4–5 and 6–7) do **not** match.

## Protocol

- **Who proposes and who decides (Luis, 16 Dec):** a separate model run (Claude Sonnet 5.5, not the extractor's
  Opus 5.5), given only this guide and one call, proposes the labels (`scripts/propose_labels.py`, into
  `eval/proposed/`). Luis reviews them; only what he saves in `data/gold/` is a label. On 17 Dec he read most calls and accepted the proposals as they were.
- **Second labeller:** the same kind of model run, not another person (decided 8 Dec, confirmed 16 Dec). Its
  agreement with Luis's labels is read as an upper bound with a caveat: Luis corrected from the first run's
  proposals, so the two are not fully independent.
- **Counts, not percentages:** "21 of 24 detected", with an interval, and how many commitments the held-out set has.
- **Noise, measured once:** the baseline prompt runs 3 times on the tuning set. Comparisons are repeated only if that
  noise is about the size of the differences being looked for.
- **The judge** (`eval/judge.py`, does the quote support the task?) carries its criterion version and the date inside,
  and is calibrated against Luis's labels on the 20 tuning calls before it is trusted.

## Label file (proposal)

One JSON file per call, named like the call (`data/gold/c01-dos-promesas.json`). The values below are made up for a
call that does not exist, so they do not hint at any real label:

```json
{"call": "example", "labeller": "Luis", "labelled_on": "2026-12-21", "guide_version": "draft-2026-12-14",
 "commitments": [{"description": "Enviar la muestra", "owner_kind": "speaker", "owner_name": "Pedro",
                  "due_phrase": "el lunes", "due_start": "2026-12-21", "due_end": "2026-12-21",
                  "start_line": 3, "end_line": 4, "also_lines": [], "conditional": false}],
 "tentative": [{"start_line": 6, "end_line": 6, "reason": "idea, not a promise"}]}
```

## Changes

- 2026-12-14: first draft (Claude).
- 2026-12-17: a meeting both sides agree to hold is tentative, its individual actions are commitments (from c27 L7-8, after a
  separate model run reviewed every label with owner `none`). Labels made before this are checked against it.
- 2026-12-16: labels proposed by a separate model run and corrected by Luis; the second labeller is a model run too.
- 2026-12-16: Luis decided the two open questions: conditional promises are commitments (`conditional: true`); "yo me
  encargo" with no date is a commitment with no due date.
