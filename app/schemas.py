"""What the model must return (structured output). The model proposes; code checks quotes and computes dates."""
from typing import Literal

from pydantic import BaseModel, Field


class ProposedCommitment(BaseModel):
    description: str = Field(description="Short task in the call's language, imperative, e.g. 'Enviar el informe'")
    owner_kind: Literal["speaker", "other", "none"] = Field(
        description="speaker: one of the listed speakers; other: someone named who is not a speaker; none: unclear")
    owner_name: str | None = Field(
        description="Exact speaker name when owner_kind=speaker; the name as said when other; null when none")
    due_phrase: str | None = Field(
        description="The words that say when, copied verbatim (e.g. 'el viernes'); null if no time was said")
    quote: str = Field(description="The promise, copied verbatim from ONE line's text (without the line prefix)")
    start_line: int = Field(description="First line needed to understand the commitment")
    end_line: int = Field(description="Last line needed; the quote must be inside start_line..end_line")


class DiscardedItem(BaseModel):
    quote: str = Field(description="Copied verbatim from one line's text")
    start_line: int
    end_line: int
    reason: str = Field(description="Why it is not a commitment, e.g. 'tentative idea', 'request not accepted'")


class Extraction(BaseModel):
    commitments: list[ProposedCommitment]
    discarded: list[DiscardedItem]
