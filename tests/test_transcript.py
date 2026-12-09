from pathlib import Path

import pytest

from app.transcript import content_hash, format_ts, parse_transcript, read_header, speakers_of

ANA = (Path(__file__).resolve().parent.parent / "data/transcripts/ana-2026-11-23.txt").read_text(encoding="utf-8")


def test_ana_has_the_four_moments_of_the_guide():
    lines = parse_transcript(ANA)
    by_ts = {format_ts(u.start_seconds): u for u in lines}
    assert by_ts["03:02"].speaker == "Ana" and "te envío el informe el viernes" in by_ts["03:02"].text
    assert by_ts["03:15"].speaker == "Julián"                       # the request (out of v1)
    assert "Podríamos revisar el presupuesto" in by_ts["09:20"].text  # the tentative idea
    assert by_ts["18:10"].text == "Yo me encargo."


def test_ana_header_and_speakers():
    header = read_header(ANA)
    assert header["date"] == "2026-11-23" and header["timezone"] == "America/Bogota"
    assert speakers_of(parse_transcript(ANA)) == ["Ana", "Julián"]


def test_line_numbers_count_utterances_not_comments():
    lines = parse_transcript("# comment\n\n00:01 · A: hola\n# another\n00:02 · B: chao\n")
    assert [(u.line_no, u.start_seconds, u.speaker) for u in lines] == [(1, 1, "A"), (2, 2, "B")]


def test_hours_are_accepted():
    assert parse_transcript("1:02:03 · A: x")[0].start_seconds == 3723


@pytest.mark.parametrize("bad", ["sin marca de tiempo", "00:05 Ana hola", "00:61 · A: x"])
def test_malformed_line_is_rejected(bad):
    with pytest.raises(ValueError):
        parse_transcript(bad)


def test_timestamps_cannot_go_backwards():
    with pytest.raises(ValueError, match="backwards"):
        parse_transcript("00:10 · A: x\n00:05 · B: y")


def test_empty_transcript_is_rejected():
    with pytest.raises(ValueError):
        parse_transcript("# only comments\n")


def test_hash_ignores_cosmetic_whitespace_but_not_content():
    a = parse_transcript("00:01 · A: hola")
    b = parse_transcript("  00:01 ·  A :  hola  \n\n")
    c = parse_transcript("00:01 · A: hola!")
    assert content_hash(a) == content_hash(b) != content_hash(c)


def test_colon_inside_text_stays_in_text():
    u = parse_transcript("00:01 · Ana: la reunión es a las 3:30")[0]
    assert u.speaker == "Ana" and u.text == "la reunión es a las 3:30"
