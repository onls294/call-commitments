"""Transcript parsing: one utterance per line, "MM:SS · Speaker: text" (HH:MM:SS also accepted)."""
import hashlib
import re
from dataclasses import dataclass

LINE_RE = re.compile(r"^(?P<ts>\d{1,2}:\d{2}(?::\d{2})?)\s*·\s*(?P<speaker>[^:]+?)\s*:\s*(?P<text>.+?)\s*$")


@dataclass(frozen=True)
class Utterance:
    line_no: int        # 1-based, counted over utterances only
    start_seconds: int
    speaker: str
    text: str


def to_seconds(ts: str) -> int:
    parts = [int(p) for p in ts.split(":")]
    if any(p >= 60 for p in parts[1:]):
        raise ValueError(f"invalid timestamp {ts!r}")
    seconds = 0
    for p in parts:
        seconds = seconds * 60 + p
    return seconds


def format_ts(seconds: int) -> str:
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def parse_transcript(text: str) -> list[Utterance]:
    """Blank lines and lines starting with '#' are skipped. Any other line must match the format,
    and timestamps cannot go backwards: a malformed transcript is rejected, not half-loaded."""
    utterances: list[Utterance] = []
    last = -1
    for physical_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        m = LINE_RE.match(line)
        if not m:
            raise ValueError(f"line {physical_no}: expected 'MM:SS · Speaker: text'")
        seconds = to_seconds(m["ts"])
        if seconds < last:
            raise ValueError(f"line {physical_no}: timestamp goes backwards")
        last = seconds
        utterances.append(Utterance(len(utterances) + 1, seconds, m["speaker"], m["text"]))
    if not utterances:
        raise ValueError("transcript has no utterances")
    return utterances


def speakers_of(utterances: list[Utterance]) -> list[str]:
    seen: list[str] = []
    for u in utterances:
        if u.speaker not in seen:
            seen.append(u.speaker)
    return seen


def content_hash(utterances: list[Utterance]) -> str:
    """Hash of the parsed content, so cosmetic whitespace changes do not count as a different call."""
    canonical = "\n".join(f"{u.start_seconds}|{u.speaker}|{u.text}" for u in utterances)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def read_header(text: str) -> dict[str, str]:
    """Optional '# key: value' lines at the top of a fixture file (external_id, date, timezone, title)."""
    header: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line.startswith("#"):
            if line:
                break
            continue
        key, sep, value = line[1:].partition(":")
        if sep:
            header[key.strip()] = value.strip()
    return header
