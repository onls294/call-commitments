"""The postcondition in code: a proposal's quote must exist in the transcript, inside the lines it claims.

Three steps, in order: exact -> normalized (case, spaces, accents) -> fuzzy (rapidfuzz partial_ratio >= 95,
flagged for review). A quote that is found but outside start_line..end_line is flagged too."""
import re
import unicodedata
from dataclasses import dataclass

from rapidfuzz import fuzz

from app.transcript import Utterance

FUZZY_THRESHOLD = 95.0


@dataclass(frozen=True)
class QuoteCheck:
    result: str               # exact | normalized | fuzzy | not_found
    line_no: int | None       # line where the quote was found (its minute comes from utterances, not the model)
    score: float | None
    in_range: bool


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text).strip()


def _find(quote: str, lines: list[Utterance]) -> QuoteCheck | None:
    for u in lines:
        if quote in u.text:
            return QuoteCheck("exact", u.line_no, 100.0, True)
    nq = normalize(quote)
    for u in lines:
        if nq and nq in normalize(u.text):
            return QuoteCheck("normalized", u.line_no, 100.0, True)
    best: QuoteCheck | None = None
    for u in lines:
        score = fuzz.partial_ratio(nq, normalize(u.text))
        if score >= FUZZY_THRESHOLD and (best is None or score > best.score):
            best = QuoteCheck("fuzzy", u.line_no, round(score, 2), True)
    return best


def check_quote(quote: str, utterances: list[Utterance], start_line: int, end_line: int) -> QuoteCheck:
    if not quote.strip():
        return QuoteCheck("not_found", None, None, False)
    in_range = [u for u in utterances if start_line <= u.line_no <= end_line]
    found = _find(quote, in_range)
    if found:
        return found
    elsewhere = _find(quote, utterances)
    if elsewhere:
        return QuoteCheck(elsewhere.result, elsewhere.line_no, elsewhere.score, False)
    return QuoteCheck("not_found", None, None, False)
