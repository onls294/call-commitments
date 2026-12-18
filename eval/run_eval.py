"""Step 8: run the extractor on the labelled calls and score it against Luis's labels (eval/scoring.py).

    .venv/Scripts/python -m eval.run_eval --runs 3                      # baseline v1 on the 20 tuning calls (noise)
    .venv/Scripts/python -m eval.run_eval --prompt v3
    .venv/Scripts/python -m eval.run_eval --holdout --models claude-opus-5-5,claude-haiku-5-5   # ONCE, by Luis
    .venv/Scripts/python -m eval.run_eval --holdout2 --prompt v3 --models claude-opus-5-5,claude-haiku-5-5  # by Luis

--holdout2 (17 Dec) is a second held-out set of new calls, written by a separate agent with no context, so that the
session that tuned the prompt has not seen them either. Calls and labels both live in data/gold/holdout2/.

The tuning labels are data/gold/<call>.json. The held-out ones (data/gold/holdout/) are read only with --holdout, and
that run is launched by Luis in his own terminal: the hook stops Claude from running any command that names the
held-out set, and this flag does. Its result file has only totals and the paired comparison, never a call or a line,
so the session that tunes the prompt can read the result without learning the answers.

Every model call goes through the same code as the app (ClaudeExtractor + build_drafts: quote check, owner check,
dates computed in code), so the number is about what a reviewer would see. Each call is billed: the script prints the
cost of every run and the cost per detected commitment.
"""
import argparse
import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from app import extract
from app.transcript import parse_transcript, read_header, speakers_of
from app.worker import build_drafts
from eval.scoring import paired, score_call, total, wilson

ROOT = Path(__file__).resolve().parent.parent
CALLS = ROOT / "eval/calls"
GOLD = ROOT / "data/gold"
RESULTS = ROOT / "eval/results"


def load_labels(split: str) -> list[dict]:
    folder = GOLD if split == "tuning" else ROOT / "eval/diag/labels" if split == "diag" else GOLD / split
    labels = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]
    if not labels:
        raise SystemExit(f"no labels in {folder.relative_to(ROOT)}: Luis saves them there after reviewing")
    return labels


def extract_call(extractor, call: str, prompt: str, calls: Path = CALLS) -> tuple[list[dict], float]:
    text = (calls / f"{call}.txt").read_text(encoding="utf-8")
    header = read_header(text)
    utterances = parse_transcript(text)
    speakers = speakers_of(utterances)
    call_date = date.fromisoformat(header["date"])
    attempt = 1
    while True:                                    # same idea as the worker: retry what can succeed later, 3 tries
        try:
            result = extractor(call_date, header.get("timezone", "America/Bogota"), speakers, utterances, prompt)
            break
        except extract.RetryableError as e:
            if attempt == 3:
                raise
            time.sleep(e.retry_after or 2 ** attempt)
            attempt += 1
    cost = extract.cost_usd(extractor.model, result.input_tokens, result.output_tokens)
    return build_drafts(result, call_date, speakers, utterances), cost


def run_once(extractor, labels: list[dict], prompt: str, calls: Path = CALLS) -> dict:
    per_call, scores, cost = [], [], 0.0
    for label in labels:
        drafts, c = extract_call(extractor, label["call"], prompt, calls)
        s = score_call(label, drafts)
        scores.append(s)
        cost += c
        per_call.append({"call": label["call"], "labels": s.labels, "detected": s.detected, "missed": s.missed,
                         "invented": s.invented, "tentative_as_firm": s.tentative_as_firm,
                         "wrong_owner": s.wrong_owner, "date_right": s.date_right, "cost_usd": c,
                         # what the model proposed, to read the misses while tuning (dropped on the held-out run)
                         "predicted": [{k: str(d[k]) if d[k] is not None else None for k in
                                        ("start_line", "end_line", "owner_kind", "owner_name", "due_phrase",
                                         "due_start", "due_end", "description")}
                                       for d in drafts if d["kind"] == "commitment"]})
    t = total(scores)
    lo, hi = wilson(t.detected, t.labels)
    summary = {"calls": len(labels), "labels": t.labels, "detected": t.detected,
               "detected_interval_95": [round(lo, 3), round(hi, 3)], "missed": t.missed, "invented": t.invented,
               "tentative_as_firm": t.tentative_as_firm, "wrong_owner": t.wrong_owner,
               "date_right_of_detected": t.date_right, "conditional": [t.conditional_detected, t.conditional_labels],
               "cost_usd": round(cost, 6),
               "cost_per_detected_usd": round(cost / t.detected, 6) if t.detected else None}
    return {"summary": summary, "per_call": per_call, "flags": t.detected_flags}


def line(model: str, run: int, s: dict) -> str:
    lo, hi = s["detected_interval_95"]
    return (f"| {model} | {run} | {s['detected']} of {s['labels']} ({lo:.2f}-{hi:.2f}) | {s['missed']} | "
            f"{s['invented']} ({s['tentative_as_firm']} tentative) | {s['date_right_of_detected']} of {s['detected']} | "
            f"USD {s['cost_usd']:.4f} |")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prompt", default="v1", choices=sorted(extract.PROMPTS))
    parser.add_argument("--models", default=extract.MODEL, help="comma-separated; two = paired comparison")
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--holdout", action="store_true", help="the held-out set, once, launched by Luis")
    parser.add_argument("--holdout2", action="store_true", help="the second held-out set (new calls), by Luis")
    parser.add_argument("--diag", action="store_true",
                        help="the diagnostic set (17 Dec): open to Claude, labels proposed by a model and not reviewed")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env.local")
    split = "holdout2" if args.holdout2 else "holdout" if args.holdout else "diag" if args.diag else "tuning"
    labels = load_labels(split)
    calls = {"holdout2": GOLD / "holdout2" / "calls", "diag": ROOT / "eval/diag/calls"}.get(split, CALLS)
    models = [m.strip() for m in args.models.split(",") if m.strip()]

    rows, flags, record = [], {}, {"split": split, "prompt": args.prompt, "prompt_hash": {}, "runs": []}
    for model in models:
        extractor = extract.ClaudeExtractor(model=model)
        record["prompt_hash"][model] = extract.prompt_hash(model, args.prompt)
        for run in range(1, args.runs + 1):
            out = run_once(extractor, labels, args.prompt, calls)
            rows.append(line(model, run, out["summary"]))
            flags.setdefault(model, out["flags"])          # first run of each model, for the paired comparison
            entry = {"model": model, "run": run, "summary": out["summary"]}
            if split in ("tuning", "diag"):                # per call only where Claude may look: held-out stays as totals
                entry["per_call"] = out["per_call"]
            record["runs"].append(entry)
    if len(models) == 2:
        record["paired"] = {"a": models[0], "b": models[1], **paired(flags[models[0]], flags[models[1]])}

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    RESULTS.mkdir(exist_ok=True)
    target = RESULTS / f"{stamp}-{split}-{args.prompt}.json"
    target.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{split}, prompt {args.prompt}, {len(labels)} calls\n")
    print("| model | run | detected (95%) | missed | invented | date right | cost |\n|---|---|---|---|---|---|---|")
    print("\n".join(rows))
    if "paired" in record:
        p = record["paired"]
        print(f"\npaired: both {p['both']}, only {p['a']} {p['only_a']}, only {p['b']} {p['only_b']}, "
              f"neither {p['neither']}, McNemar p = {p['mcnemar_p']}")
    print(f"\nsaved {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
