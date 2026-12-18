"""Due dates in Spanish, computed in code from the phrase the model copied. The model never computes a date.

resolve("el viernes", date(2026, 11, 23)) -> Due("day", 2026-11-27, 2026-11-27)
Anything not understood -> Due("none", vague=True): the draft is flagged, never guessed."""
import calendar
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, timedelta

WEEKDAYS = {"lunes": 0, "martes": 1, "miercoles": 2, "jueves": 3, "viernes": 4, "sabado": 5, "domingo": 6}
MONTHS = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
     "noviembre", "diciembre"], start=1)}
MONTHS["setiembre"] = 9
NUMBERS = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7,
           "ocho": 8, "nueve": 9, "diez": 10, "quince": 15, "veinte": 20, "treinta": 30}


@dataclass(frozen=True)
class Due:
    kind: str                 # day | range | none
    start: date | None = None
    end: date | None = None
    vague: bool = False       # a phrase was said but could not be resolved


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text)).strip()


def _day(d: date) -> Due:
    return Due("day", d, d)


def _next_weekday(ref: date, weekday: int) -> date:
    """The next one strictly after the call date: 'el viernes' said on a Friday means next week's Friday."""
    days = (weekday - ref.weekday()) % 7
    return ref + timedelta(days=days or 7)


def _count(word: str) -> int | None:
    return int(word) if word.isdigit() else NUMBERS.get(word)


def _bare_day(day: int, call_date: date) -> Due:
    """The next day-of-month `day` on or after the call date ("el 20", "antes del 20")."""
    year, month = call_date.year, call_date.month
    for _ in range(3):
        try:
            if (d := date(year, month, day)) >= call_date:
                return _day(d)
        except ValueError:
            pass
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return Due("none", vague=True)


def _first_working_day(year: int, month: int) -> date:
    """Monday to Friday, skipping the fixed holidays that fall on a 1st in Colombia (1 Jan, 1 May)."""
    d = date(year, month, 1)
    while d.weekday() >= 5 or (d.month, d.day) in {(1, 1), (5, 1)}:
        d += timedelta(days=1)
    return d


def resolve(phrase: str | None, call_date: date) -> Due:
    if not phrase or not phrase.strip():
        return Due("none")
    p = _norm(phrase)

    # Explicit date: "el 27 de noviembre", "27 de nov"
    m = re.search(r"\b(\d{1,2}) de (\w+)", p)
    if m and m.group(2)[:3] in {k[:3] for k in MONTHS}:
        month = next(v for k, v in MONTHS.items() if k[:3] == m.group(2)[:3])
        day = int(m.group(1))
        for year in (call_date.year, call_date.year + 1):
            try:
                d = date(year, month, day)
            except ValueError:
                return Due("none", vague=True)
            if d >= call_date:
                return _day(d)
    # "entre el 10 y el 12": a range of two bare days (diagnostic set, 17 Dec)
    m = re.search(r"\bentre el (\d{1,2}) y el (\d{1,2})\b", p)
    if m:
        a, b = _bare_day(int(m.group(1)), call_date), _bare_day(int(m.group(2)), call_date)
        if a.start and b.start and a.start <= b.start:
            return Due("range", a.start, b.start)
    # "el primer día hábil del mes / del año / de enero" (diagnostic set, 17 Dec)
    m = re.search(r"\bprimer dia habil (?:del (mes|ano)|de (\w+))", p)
    if m:
        if m.group(1) == "ano" or m.group(2) == "enero":
            d = _first_working_day(call_date.year, 1)
            return _day(d if d >= call_date else _first_working_day(call_date.year + 1, 1))
        if m.group(1) == "mes":
            d = _first_working_day(call_date.year, call_date.month)
            if d < call_date:
                y, mo = (call_date.year + 1, 1) if call_date.month == 12 else (call_date.year, call_date.month + 1)
                d = _first_working_day(y, mo)
            return _day(d)
        if m.group(2) in MONTHS:
            month = MONTHS[m.group(2)]
            year = call_date.year if month > call_date.month else call_date.year + 1
            return _day(_first_working_day(year, month))
    # A weekday with its day number ("el viernes 20", "miércoles 9"): the number is the more precise of the two
    # (diagnostic set, 17 Dec: the weekday alone sent "el viernes 20" said on Tue 10 Nov to Fri 13)
    for name in WEEKDAYS:
        m = re.search(rf"\b{name} (?:el )?(\d{{1,2}})\b(?! (?:de|por))", p)
        if m and 1 <= int(m.group(1)) <= 31:
            return _bare_day(int(m.group(1)), call_date)
    # A weekday wins over "mañana" ("el viernes en la mañana")
    for name, wd in WEEKDAYS.items():
        if re.search(rf"\b{name}\b", p):
            return _day(_next_weekday(call_date, wd))
    # A bare day of the month ("el 20", "antes del 20"): the next one on or after the call date (17 Dec, from c26)
    m = re.search(r"\b(?:el|del) (\d{1,2}|" + "|".join(NUMBERS) + r")\b(?! (?:de|por|dias?|semanas?))", p)
    if m and 1 <= (n := _count(m.group(1))) <= 31:
        return _bare_day(n, call_date)          # "antes del quince" too (pilot, 17 Dec)
    if re.search(r"\bpasado manana\b", p):
        return _day(call_date + timedelta(days=2))
    if re.search(r"\b(hoy|today|ahorita|ahora|apenas colguemos|esta tarde|esta noche|en un rato|en un ratico)\b", p):
        return _day(call_date)
    if re.search(r"\bmanana\b", p) and (not re.search(r"\b(la|en la|por la) manana\b", p)
                                        or re.search(r"^manana\b|\bmanana (en|por) la manana\b", p)):
        return _day(call_date + timedelta(days=1))
    # "en 3 días", "en dos semanas", "dentro de una semana"
    m = re.search(r"\b(?:en|dentro de) (\w+) dias? habiles\b", p)
    if m and (count := _count(m.group(1))):    # Monday to Friday (pilot, 17 Dec: "en dos días hábiles" fell on a Sunday)
        d = call_date
        while count:
            d += timedelta(days=1)
            count -= d.weekday() < 5
        return _day(d)
    m = re.search(r"\b(?:en|dentro de) (\w+) (dias?|semanas?)\b", p)
    count = _count(m.group(1)) if m else None
    if m and count:
        return _day(call_date + timedelta(days=count * (7 if m.group(2).startswith("semana") else 1)))
    # Weeks are working weeks, Monday to Friday (labelling guide, 14 Dec): before 17 Dec they ran to Sunday.
    if re.search(r"\bfin de semana\b", p):
        saturday = call_date + timedelta(days=(5 - call_date.weekday()) % 7)
        return Due("range", saturday, saturday + timedelta(days=1))
    if re.search(r"\b(esta semana|en la semana)\b", p):
        friday = call_date + timedelta(days=4 - call_date.weekday())
        return Due("range", call_date, max(friday, call_date))
    if re.search(r"\b(proxima semana|semana que viene|otra semana|siguiente semana)\b", p):
        monday = call_date + timedelta(days=7 - call_date.weekday())
        return Due("range", monday, monday + timedelta(days=4))
    # "la segunda semana de enero": the week of that month's 2nd Monday, Monday to Friday
    m = re.search(r"\b(primera|segunda|tercera|cuarta) semana de (\w+)", p)
    if m and m.group(2) in MONTHS:
        month = MONTHS[m.group(2)]
        year = call_date.year if month >= call_date.month else call_date.year + 1
        first_monday = date(year, month, 1) + timedelta(days=(7 - date(year, month, 1).weekday()) % 7)
        monday = first_monday + timedelta(weeks=["primera", "segunda", "tercera", "cuarta"].index(m.group(1)))
        return Due("range", monday, monday + timedelta(days=4))
    # "a fin de mes" is the last day only (labelling guide); before 17 Dec it was a range from the call date
    if re.search(r"\b(fin|final|finales|cierre) de(l)? mes\b", p):
        return _day(date(call_date.year, call_date.month, calendar.monthrange(call_date.year, call_date.month)[1]))
    # "en enero", "para diciembre": the whole month, next occurrence
    for name, month in MONTHS.items():
        if re.search(rf"\b{name}\b", p):
            year = call_date.year if month >= call_date.month else call_date.year + 1
            first = max(date(year, month, 1), call_date)
            return Due("range", first, date(year, month, calendar.monthrange(year, month)[1]))
    return Due("none", vague=True)
