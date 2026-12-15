"""A fake model: no API calls, no cost. Returns what a good extraction of Ana's call looks like."""
from app.extract import FatalError, LLMResult, RetryableError
from app.schemas import DiscardedItem, Extraction, ProposedCommitment

ANA_EXTRACTION = Extraction(
    commitments=[
        ProposedCommitment(description="Enviar el informe con el detalle por región", owner_kind="speaker",
                           owner_name="Ana", due_phrase="el viernes",
                           quote="te envío el informe el viernes con el detalle por región",
                           start_line=4, end_line=5),
        ProposedCommitment(description="Pasar el contrato firmado al área legal", owner_kind="speaker",
                           owner_name="Julián", due_phrase=None, quote="Yo me encargo.", start_line=11, end_line=12),
    ],
    discarded=[DiscardedItem(quote="Podríamos revisar el presupuesto en enero", start_line=9, end_line=10,
                             reason="tentative idea, no firm promise")],
)


class FakeModel:
    def __init__(self, extraction=ANA_EXTRACTION, errors=()):
        self.extraction = extraction
        self.errors = list(errors)      # raised in order, one per call, before answering
        self.calls = 0
        self.before_return = None       # hook: runs after "the model answered", before the worker saves
        self.prompt_versions = []       # which prompt each call was asked with

    def __call__(self, call_date, tz, speakers, utterances, prompt_version="v1"):
        self.calls += 1
        self.prompt_versions.append(prompt_version)
        if self.errors:
            raise self.errors.pop(0)
        if self.before_return:
            self.before_return()
        return LLMResult(self.extraction, 1000, 500, "end_turn", 10, self.extraction.model_dump())


__all__ = ["FakeModel", "ANA_EXTRACTION", "RetryableError", "FatalError"]
