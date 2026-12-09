"""Canonical facts a provider/handler reports about one operation.

Handlers and provider adapters *produce facts*. They never conclude ``completed``: the
host's ReceiptClassifier combines these facts with the capability's declared completion
contract. ``result.success`` only says the tool invocation itself ran.

A plugin reports facts under the ``operation_facts`` key of its structured result.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
import re
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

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
ProviderUsageCostBasis = Literal["reported", "estimated", "unavailable"]


class ProviderUsageFact(BaseModel):
    """Provider usage and native pricing facts for one operation."""

    provider: str = Field(
        ...,
        min_length=2,
        max_length=50,
        pattern=r"^[a-z][a-z0-9_.-]{1,49}$",
    )
    sku: str = Field(..., min_length=1, max_length=100)
    units: Decimal = Field(..., gt=0, allow_inf_nan=False)
    unit: str | None = Field(default=None, max_length=30)
    native_currency: str = Field(..., pattern=r"^[A-Z]{3}$")
    native_amount: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)
    cost_basis: ProviderUsageCostBasis
    credential: str = Field(
        ...,
        min_length=2,
        max_length=64,
        pattern=r"^[A-Z][A-Z0-9_]{1,63}$",
    )
    metadata: dict[str, str | int | float | bool | None] = Field(
        default_factory=dict,
        max_length=20,
    )

    model_config = {"extra": "forbid"}

    @field_validator("metadata")
    @classmethod
    def _valid_metadata_keys(
        cls, value: dict[str, str | int | float | bool | None]
    ) -> dict[str, str | int | float | bool | None]:
        invalid = [key for key in value if re.fullmatch(r"[a-z][a-z0-9_]{0,39}", key) is None]
        if invalid:
            raise ValueError("metadata keys must match ^[a-z][a-z0-9_]{0,39}$")
        return value

    @model_validator(mode="after")
    def _coherent_amount(self) -> "ProviderUsageFact":
        if self.cost_basis == "unavailable" and self.native_amount is not None:
            raise ValueError("native_amount must be None when cost_basis is 'unavailable'")
        if self.cost_basis != "unavailable" and self.native_amount is None:
            raise ValueError("native_amount is required unless cost_basis is 'unavailable'")
        return self


def provider_usage(
    *,
    provider: str,
    sku: str,
    units: Decimal | int | float,
    native_currency: str,
    cost_basis: ProviderUsageCostBasis,
    credential: str,
    unit: str | None = None,
    native_amount: Decimal | int | float | None = None,
    metadata: Mapping[str, str | int | float | bool | None] | None = None,
) -> ProviderUsageFact:
    """Build and validate a provider usage fact."""
    values: dict[str, Any] = {
        "provider": provider,
        "sku": sku,
        "units": units,
        "native_currency": native_currency,
        "cost_basis": cost_basis,
        "credential": credential,
        "unit": unit,
        "native_amount": native_amount,
    }
    if metadata is not None:
        values["metadata"] = dict(metadata)
    return ProviderUsageFact(**values)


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
    provider_usage: list[ProviderUsageFact] = Field(default_factory=list, max_length=20)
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
