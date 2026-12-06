"""Canonical facts a provider/handler reports about one operation.

Handlers and provider adapters *produce facts*. They never conclude ``completed``: the
host's ReceiptClassifier combines these facts with the capability's declared completion
contract. ``result.success`` only says the tool invocation itself ran.

A plugin reports facts under the ``operation_facts`` key of its structured result.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from .operator import (
    SESSION_FACTS_CONFLICT,
    SESSION_FACTS_MALFORMED,
    SESSION_FACTS_OPERATION_VERIFICATION_MISMATCH,
    SessionFacts,
)

OPERATION_FACTS_KEY = "operation_facts"

ProviderOutcome = Literal["accepted", "succeeded", "failed", "unknown", "not_applicable"]
MutationFact = Literal["none", "confirmed", "uncertain"]
VerificationFact = Literal["not_required", "verified", "mismatch", "pending", "unavailable"]
TargetOutcome = Literal["succeeded", "failed", "unknown", "skipped"]
OperationPhase = Literal["single", "accepted", "delivered"]


class TargetFact(BaseModel):
    """Outcome for one exact resource the operation was asked to affect."""

    target_ref: str = Field(..., min_length=1, max_length=512)
    outcome: TargetOutcome
    verified_fields: list[str] = Field(default_factory=list)
    mismatched_fields: list[str] = Field(default_factory=list)
    missing_effects: list[str] = Field(default_factory=list)
    # Hierarchical operations: what this target effectively holds after the operation, and (observability
    # only) how the provider physically represents it when that differs. Both are facts, not completion.
    effective_values: dict[str, Any] = Field(default_factory=dict)
    provider_representation: dict[str, Any] = Field(default_factory=dict)

    model_config = {"extra": "forbid"}


class OperationFacts(BaseModel):
    provider_outcome: ProviderOutcome
    mutation: MutationFact = "none"
    verification: VerificationFact = "not_required"
    targets: list[TargetFact] = Field(default_factory=list)
    partial: bool = False
    phase: OperationPhase = "single"
    receipt_kinds: list[str] = Field(default_factory=list)
    prepared_action_id: str | None = None
    interaction_ref: str | None = None
    provider_receipt: dict[str, Any] | None = None
    #: Typed level-2 session facts. The canonical place is this field; a provider may also send
    #: them under ``provider_receipt.session_facts`` and this model lifts that form.
    session_facts: SessionFacts | None = None
    reconciliation_ref: str | None = None

    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def _coherent(self) -> "OperationFacts":
        if self.mutation == "confirmed" and self.provider_outcome in {"failed", "not_applicable"}:
            raise ValueError("a confirmed mutation cannot come from a failed or inapplicable outcome")
        if self.verification == "verified" and self.mutation == "none":
            raise ValueError("verified requires a mutation fact other than none")
        if self.partial and len(self.targets) < 2:
            raise ValueError("partial operations must report at least two targets")
        if any(t.mismatched_fields for t in self.targets) and self.verification == "verified":
            raise ValueError("verified operations cannot report mismatched fields")
        if isinstance(self.provider_receipt, Mapping):
            nested = self.provider_receipt.get("session_facts")
            if nested is None and {
                "entry_ref",
                "verification",
            }.issubset(self.provider_receipt):
                nested = dict(self.provider_receipt)
            if nested is not None:
                try:
                    parsed = SessionFacts.model_validate(nested)
                except ValueError as exc:
                    raise ValueError(
                        f"{SESSION_FACTS_MALFORMED}:provider_receipt"
                    ) from exc
                if self.session_facts is not None and self.session_facts != parsed:
                    raise ValueError(f"{SESSION_FACTS_CONFLICT}:provider_receipt")
                if self.session_facts is None:
                    self.session_facts = parsed
        if self.session_facts is not None:
            state = str(self.session_facts.verification.state)
            if self.verification in {"verified", "mismatch", "unavailable"} and (
                str(self.verification) != state
            ):
                raise ValueError(
                    f"{SESSION_FACTS_OPERATION_VERIFICATION_MISMATCH}:"
                    f"{self.verification}!={state}"
                )
        return self


def extract_operation_facts(payload: Any) -> OperationFacts | None:
    """Return the facts embedded in a structured tool result, or ``None`` when absent."""
    if not isinstance(payload, Mapping) or OPERATION_FACTS_KEY not in payload:
        return None
    return OperationFacts.model_validate(payload[OPERATION_FACTS_KEY])
