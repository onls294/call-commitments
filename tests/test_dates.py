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
    ("esta semana", MON, FRI),                                    # working week (guide): Mon-Fri, not to Sunday
    ("la próxima semana", date(2026, 11, 30), date(2026, 12, 4)),
    ("a fin de mes", date(2026, 11, 30), date(2026, 11, 30)),     # the guide: last day only
    ("este fin de semana", date(2026, 11, 28), SUN),
    ("la segunda semana de enero", date(2027, 1, 11), date(2027, 1, 15)),   # 2nd Monday of Jan 2027 is the 11th
    ("today", MON, MON),
    ("ahora apenas colguemos", MON, MON),
    ("el 20", date(2026, 12, 20), date(2026, 12, 20)),           # said on the 23rd: next month's 20th
    ("antes del 25", date(2026, 11, 25), date(2026, 11, 25)),
    ("el 30 de noviembre", date(2026, 11, 30), date(2026, 11, 30)),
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


# Diagnostic set (17 Dec): the phrase was right and the code computed the wrong date.
@pytest.mark.parametrize("phrase,call,expected", [
    ("el viernes 20", date(2026, 11, 10), ("day", date(2026, 11, 20), date(2026, 11, 20))),
    ("miércoles 9, a las diez", date(2026, 11, 30), ("day", date(2026, 12, 9), date(2026, 12, 9))),
    ("el martes 5, a las seis de la mañana", date(2026, 12, 30), ("day", date(2027, 1, 5), date(2027, 1, 5))),
    ("este viernes, el 4", date(2026, 11, 30), ("day", date(2026, 12, 4), date(2026, 12, 4))),
    ("entre el 10 y el 12", date(2026, 11, 24), ("range", date(2026, 12, 10), date(2026, 12, 12))),
    ("el primer día hábil del mes", date(2026, 11, 24), ("day", date(2026, 12, 1), date(2026, 12, 1))),
    ("el primer día hábil del año", date(2026, 12, 28), ("day", date(2027, 1, 4), date(2027, 1, 4))),
    ("en un rato", date(2026, 12, 2), ("day", date(2026, 12, 2), date(2026, 12, 2))),
])
def test_dates_found_by_the_diagnostic_set(phrase, call, expected):
    d = resolve(phrase, call)
    assert (d.kind, d.start, d.end) == expected


# Pilot calls (17 Dec): found by reading the drafts the app saved for p00, p03 and p06.
@pytest.mark.parametrize("phrase,call,expected", [
    ("en dos días hábiles", date(2026, 12, 11), ("day", date(2026, 12, 15), date(2026, 12, 15))),
    ("mañana en la mañana", date(2026, 12, 1), ("day", date(2026, 12, 2), date(2026, 12, 2))),
    ("antes del quince", date(2026, 12, 4), ("day", date(2026, 12, 15), date(2026, 12, 15))),
    ("el viernes en la mañana", date(2026, 11, 23), ("day", date(2026, 11, 27), date(2026, 11, 27))),
    ("en la mañana", date(2026, 11, 23), ("none", None, None)),
])
def test_dates_found_in_the_pilot_drafts(phrase, call, expected):
    d = resolve(phrase, call)
    assert (d.kind, d.start, d.end) == expected
