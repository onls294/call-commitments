"""Step 8: score a model's drafts against Luis's labels, with the matching rule written in docs/labelling-guide.md
before any label existed (David, 7 Dec). Pure functions: no API, no database.

A prediction IS a label when their line ranges share a line (or the prediction shares one with the label's
also_lines) AND the owner is the same, case and spaces ignored. An unclear owner (`none`) never matches: a model that
always says "unclear" is not rewarded. Labels are taken in line order; each takes the first free prediction."""
import math
from dataclasses import dataclass, field

from app.matching import overlaps


def _owner(name: str | None) -> str:
    return " ".join((name or "").split()).casefold()


def _touches(pred: dict, label: dict) -> bool:
    if overlaps(pred["start_line"], pred["end_line"], label["start_line"], label["end_line"]):
        return True
    return any(pred["start_line"] <= line <= pred["end_line"] for line in label.get("also_lines", []))


def _same_owner(pred: dict, label: dict) -> bool:
    if label.get("owner_kind") == "none" or pred.get("owner_kind") == "none":
        return False
    return bool(_owner(label.get("owner_name"))) and _owner(pred.get("owner_name")) == _owner(label.get("owner_name"))


def _iso(value) -> str:
    return value.isoformat() if hasattr(value, "isoformat") else (value or "")


@dataclass
class CallScore:
    labels: int = 0
    detected: int = 0
    missed: int = 0
    invented: int = 0
    tentative_as_firm: int = 0        # an invented one that sits on a line labelled tentative
    wrong_owner: int = 0              # missed, but a prediction was on its lines with another (or no) owner
    date_right: int = 0               # among the detected
    conditional_labels: int = 0
    conditional_detected: int = 0
    detected_flags: list[bool] = field(default_factory=list)   # per label, in line order (for paired comparisons)


def score_call(label_file: dict, drafts: list[dict]) -> CallScore:
    preds = sorted((d for d in drafts if d["kind"] == "commitment"), key=lambda d: (d["start_line"], d["end_line"]))
    labels = sorted(label_file.get("commitments", []), key=lambda c: (c["start_line"], c["end_line"]))
    used: set[int] = set()
    s = CallScore(labels=len(labels))
    for label in labels:
        hit = next((i for i, p in enumerate(preds) if i not in used and _touches(p, label) and _same_owner(p, label)),
                   None)
        s.conditional_labels += bool(label.get("conditional"))
        if hit is None:
            s.missed += 1
            s.detected_flags.append(False)
            s.wrong_owner += any(i not in used and _touches(p, label) for i, p in enumerate(preds))
            continue
        used.add(hit)
        s.detected += 1
        s.detected_flags.append(True)
        s.conditional_detected += bool(label.get("conditional"))
        pred = preds[hit]
        s.date_right += (_iso(pred.get("due_start")), _iso(pred.get("due_end"))) == \
                        (label.get("due_start") or "", label.get("due_end") or "")
    for i, p in enumerate(preds):
        if i in used:
            continue
        s.invented += 1
        s.tentative_as_firm += any(overlaps(p["start_line"], p["end_line"], t["start_line"], t["end_line"])
                                   for t in label_file.get("tentative", []))
    return s


def total(scores: list[CallScore]) -> CallScore:
    t = CallScore()
    for s in scores:
        for name in ("labels", "detected", "missed", "invented", "tentative_as_firm", "wrong_owner", "date_right",
                     "conditional_labels", "conditional_detected"):
            setattr(t, name, getattr(t, name) + getattr(s, name))
        t.detected_flags += s.detected_flags
    return t


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for k of n. Counts are reported as counts; the interval says how much they can move."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def paired(a: list[bool], b: list[bool]) -> dict:
    """Same labels, two models: how many only A detected, only B, and the exact two-sided McNemar p-value."""
    assert len(a) == len(b)
    only_a = sum(x and not y for x, y in zip(a, b))
    only_b = sum(y and not x for x, y in zip(a, b))
    n, k = only_a + only_b, min(only_a, only_b)
    p = 1.0 if n == 0 else min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2 ** n)
    return {"both": sum(x and y for x, y in zip(a, b)), "only_a": only_a, "only_b": only_b,
            "neither": sum(not x and not y for x, y in zip(a, b)), "mcnemar_p": round(p, 4)}
