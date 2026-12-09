from app.quotes import check_quote
from app.transcript import parse_transcript

LINES = parse_transcript(
    "03:02 · Ana: Claro, te envío el informe el viernes con el detalle por región.\n"
    "09:20 · Ana: Podríamos revisar el presupuesto en enero.\n"
    "17:55 · Ana: Falta que alguien le pase el contrato firmado.\n"
    "18:10 · Julián: Yo me encargo.\n")


def test_exact():
    c = check_quote("te envío el informe el viernes", LINES, 1, 1)
    assert (c.result, c.line_no, c.in_range) == ("exact", 1, True)


def test_normalized_case_spaces_accents():
    c = check_quote("TE ENVIO  el informe el viernes", LINES, 1, 1)
    assert c.result == "normalized" and c.line_no == 1


def test_fuzzy_is_found_but_flagged():
    c = check_quote("te envío el infome el viernes", LINES, 1, 1)
    assert c.result == "fuzzy" and c.score >= 95


def test_invented_quote_is_not_found():
    assert check_quote("le mando la factura mañana", LINES, 1, 4).result == "not_found"


def test_quote_outside_its_range_is_found_but_marked():
    c = check_quote("Yo me encargo.", LINES, 1, 2)
    assert c.result == "exact" and c.line_no == 4 and not c.in_range


def test_yo_me_encargo_with_its_context_range():
    c = check_quote("Yo me encargo.", LINES, 3, 4)
    assert c.in_range and c.line_no == 4


def test_empty_quote():
    assert check_quote("  ", LINES, 1, 4).result == "not_found"
