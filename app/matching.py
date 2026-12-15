"""Step 6, prompt change: match a new draft against the commitments already approved for the same call.

The rule (David, 7 Dec; the same one the evaluation uses in step 7): two items are the same commitment when their
line ranges share at least one line AND the owner is the same (case and spaces ignored).
- one approved task with overlap + same owner      -> "already_approved": shown with a link to it, no approve form
- overlap but another owner, no owner, or several  -> "possible_duplicate": shown, and the person decides
- no overlap                                       -> new: reviewed as usual
A new draft is never hidden: an already-approved match is still on the screen, with the task it matched."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Approved:
    commitment_id: int
    start_line: int
    end_line: int
    owner_name: str | None
    description: str


@dataclass(frozen=True)
class Match:
    kind: str                       # "already_approved" | "possible_duplicate"
    tasks: tuple[Approved, ...]


def _owner(name: str | None) -> str:
    return " ".join((name or "").split()).casefold()


def overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start <= b_end and b_start <= a_end


def match(start_line: int, end_line: int, owner_name: str | None, approved: list[Approved]) -> Match | None:
    touching = [a for a in approved if overlaps(start_line, end_line, a.start_line, a.end_line)]
    if not touching:
        return None
    # No owner on either side is not "the same owner": it is unclear, so the person decides.
    same_owner = [a for a in touching if _owner(owner_name) and _owner(a.owner_name) == _owner(owner_name)]
    if len(touching) == 1 and len(same_owner) == 1:
        return Match("already_approved", tuple(same_owner))
    return Match("possible_duplicate", tuple(touching))
