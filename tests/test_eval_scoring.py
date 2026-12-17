"""Step 8: the matching rule of docs/labelling-guide.md, the totals, the paired comparison and the judge's
calibration pairs. No API: the judge runs on a fake client."""
from datetime import date
from types import SimpleNamespace

from eval.judge import Judge, calibrate, calibration_pairs
from eval.scoring import paired, score_call, total, wilson


def label(start, end, owner="Ana", kind="speaker", due=("", ""), also=(), conditional=False):
    return {"description": "x", "owner_kind": kind, "owner_name": owner, "due_start": due[0], "due_end": due[1],
            "start_line": start, "end_line": end, "also_lines": list(also), "conditional": conditional}


def draft(start, end, owner="Ana", kind="speaker", due=(None, None)):
    return {"kind": "commitment", "start_line": start, "end_line": end, "owner_kind": kind, "owner_name": owner,
            "due_start": due[0], "due_end": due[1]}


def test_shared_line_and_same_owner_is_detected_and_owner_case_is_ignored():
    s = score_call({"commitments": [label(4, 5, "Ana")]}, [draft(5, 6, " ana ")])
    assert (s.detected, s.missed, s.invented) == (1, 0, 0)


def test_ranges_next_to_each_other_do_not_match():
    s = score_call({"commitments": [label(4, 5)]}, [draft(6, 7)])
    assert (s.detected, s.missed, s.invented) == (0, 1, 1)


def test_unclear_owner_never_matches_unclear_owner():
    s = score_call({"commitments": [label(3, 3, "", "none")]}, [draft(3, 3, None, "none")])
    assert (s.detected, s.missed, s.wrong_owner, s.invented) == (0, 1, 1, 1)


def test_repeat_in_also_lines_matches_and_one_prediction_counts_once():
    s = score_call({"commitments": [label(2, 2, also=[7])]}, [draft(7, 7), draft(2, 2)])
    assert (s.detected, s.invented) == (1, 1)          # the second prediction of the same promise is invented


def test_invented_on_a_tentative_line_is_counted_apart():
    s = score_call({"commitments": [], "tentative": [{"start_line": 6, "end_line": 6, "reason": "idea"}]},
                   [draft(6, 6)])
    assert (s.invented, s.tentative_as_firm) == (1, 1)


def test_date_is_scored_on_detected_only_and_dates_compare_as_iso():
    gold = {"commitments": [label(1, 1, due=("2026-11-27", "2026-11-27")), label(5, 5, due=("", ""))]}
    s = score_call(gold, [draft(1, 1, due=(date(2026, 11, 27), date(2026, 11, 27))), draft(5, 5)])
    assert (s.detected, s.date_right) == (2, 2)
    s = score_call(gold, [draft(1, 1, due=(date(2026, 11, 26), date(2026, 11, 26)))])
    assert (s.detected, s.date_right) == (1, 0)


def test_discarded_drafts_are_not_predictions():
    s = score_call({"commitments": [label(1, 1)]}, [{**draft(1, 1), "kind": "discarded"}])
    assert (s.detected, s.invented) == (0, 0)


def test_totals_interval_and_paired():
    t = total([score_call({"commitments": [label(1, 1, conditional=True)]}, [draft(1, 1)]),
               score_call({"commitments": [label(1, 1)]}, [])])
    assert (t.labels, t.detected, t.conditional_detected, t.detected_flags) == (2, 1, 1, [True, False])
    lo, hi = wilson(21, 24)
    assert 0.6 < lo < 0.875 < hi < 1
    p = paired([True, True, False, True], [True, False, False, False])
    assert (p["both"], p["only_a"], p["only_b"], p["neither"]) == (1, 2, 0, 1) and p["mcnemar_p"] == 0.5


class FakeClient:
    """Says supported when the task's word appears in the lines."""
    def __init__(self):
        self.messages = self

    def parse(self, **kw):
        content = kw["messages"][0]["content"]
        task = content.split("\n")[0].removeprefix("Task: ")
        lines = content.split("<lines>")[1]
        verdict = "supported" if task.split()[-1] in lines else "not_supported"
        return SimpleNamespace(parsed_output=SimpleNamespace(verdict=verdict, reason="fake"), stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=100, output_tokens=10))


def test_calibration_pairs_and_counts():
    gold = {"call": "c", "commitments": [{**label(1, 1), "description": "Enviar informe"},
                                         {**label(2, 2), "description": "Llamar proveedor"}]}
    lines = ["Ana: te envío el informe", "Ana: yo llamo al proveedor"]
    pairs = calibration_pairs(gold, lines)
    assert [expected for _, _, expected in pairs] == [True, True, False, False]
    result = calibrate(Judge(client=FakeClient()), [(gold, lines)])
    assert (result["right"], result["wrong"]) == (4, 0) and result["criterion"].startswith("judge-v1")
