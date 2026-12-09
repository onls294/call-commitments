from datetime import date

import pytest

from app.dates import Due, resolve

MON, FRI, SUN = date(2026, 11, 23), date(2026, 11, 27), date(2026, 11, 29)


@pytest.mark.parametrize("said_on, expected", [
    (MON, date(2026, 11, 27)),   # Ana's call: Monday + "el viernes" = Fri 27
    (FRI, date(2026, 12, 4)),    # said on a Friday: next week's Friday, never today
    (SUN, date(2026, 12, 4)),
])
def test_el_viernes(said_on, expected):
    assert resolve("el viernes", said_on) == Due("day", expected, expected)


@pytest.mark.parametrize("phrase, start, end", [
    ("mañana", date(2026, 11, 24), date(2026, 11, 24)),
    ("pasado mañana", date(2026, 11, 25), date(2026, 11, 25)),
    ("hoy mismo", MON, MON),
    ("el viernes en la mañana", date(2026, 11, 27), date(2026, 11, 27)),
    ("el miércoles", date(2026, 11, 25), date(2026, 11, 25)),
    ("en tres días", date(2026, 11, 26), date(2026, 11, 26)),
    ("dentro de 2 semanas", date(2026, 12, 7), date(2026, 12, 7)),
    ("el 27 de noviembre", date(2026, 11, 27), date(2026, 11, 27)),
    ("el 5 de enero", date(2027, 1, 5), date(2027, 1, 5)),
    ("esta semana", MON, date(2026, 11, 29)),
    ("la próxima semana", date(2026, 11, 30), date(2026, 12, 6)),
    ("a fin de mes", MON, date(2026, 11, 30)),
    ("en enero", date(2027, 1, 1), date(2027, 1, 31)),
])
def test_phrases(phrase, start, end):
    due = resolve(phrase, MON)
    assert (due.start, due.end) == (start, end) and not due.vague


def test_ranges_are_ranges():
    assert resolve("la próxima semana", MON).kind == "range"


def test_no_phrase_is_no_date_and_not_vague():
    assert resolve(None, MON) == Due("none")


def test_unknown_phrase_is_flagged_not_guessed():
    assert resolve("cuando pueda", MON) == Due("none", vague=True)


def test_impossible_date_is_vague():
    assert resolve("el 31 de febrero", MON).vague
