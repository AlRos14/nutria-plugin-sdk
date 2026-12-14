"""Capability transmission contracts declared in plugin manifests.

A transmission contract states whether a capability stays local or crosses a
declared route to a symbolic receiver. It is declaration data only: this module
defines and validates the contract and performs no transmission itself.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

#: Maximum number of routes one transmission contract may declare.
MAX_TRANSMISSION_ROUTES = 32

#: Maximum number of fields one transmission route may declare.
MAX_TRANSMISSION_FIELDS_PER_ROUTE = 128

#: Maximum number of phases one transmission route may declare.
MAX_TRANSMISSION_PHASES_PER_ROUTE = 4

_SLUG_PATTERN = r"^[a-z][a-z0-9_.-]{0,95}$"
_IDENTIFIER_PATTERN = r"^[A-Za-z_][A-Za-z0-9_.-]{0,127}$"

TransmissionMode = Literal["local", "mediated"]
TransmissionProtocol = Literal["https", "mcp", "smtp", "imap", "ssh", "cli", "public_web"]
TransmissionPhase = Literal["read", "preview", "execute", "maintenance"]
TransmissionSource = Literal[
    "argument",
    "resource",
    "artifact",
    "state",
    "setting",
    "credential",
    "constant",
    "derived",
    "response",
]


class TransmissionField(BaseModel):
    """One named value a transmission route may carry.

    ``binding`` names where the value is bound (for example a setting or
    credential name); it is a name only, never a value.
    """

    name: str = Field(..., pattern=_IDENTIFIER_PATTERN)
    source: TransmissionSource
    required: bool = Field(default=True, strict=True)
    binding: str | None = Field(default=None, pattern=_IDENTIFIER_PATTERN)

    model_config = {"extra": "forbid", "strict": True}


class TransmissionRoute(BaseModel):
    """One declared route from a capability to a symbolic receiver."""

    id: str = Field(..., pattern=_SLUG_PATTERN)
    receiver: str = Field(..., pattern=_SLUG_PATTERN)
    protocol: TransmissionProtocol
    phases: list[TransmissionPhase] = Field(
        ..., min_length=1, max_length=MAX_TRANSMISSION_PHASES_PER_ROUTE
    )
    fields: list[TransmissionField] = Field(..., max_length=MAX_TRANSMISSION_FIELDS_PER_ROUTE)
    max_calls: int = Field(default=1, strict=True, ge=1, le=128)

    model_config = {"extra": "forbid", "strict": True}

    @model_validator(mode="after")
    def _validate_unique_entries(self) -> "TransmissionRoute":
        if len(self.phases) != len(set(self.phases)):
            raise ValueError("transmission route phases must not contain duplicates")
        field_names = [field.name for field in self.fields]
        if len(field_names) != len(set(field_names)):
            raise ValueError("transmission route fields must not repeat a field name")
        return self


class TransmissionContract(BaseModel):
    """Whether a capability is local, or mediated along declared routes."""

    mode: TransmissionMode
    routes: list[TransmissionRoute] = Field(
        default_factory=list, max_length=MAX_TRANSMISSION_ROUTES
    )

    model_config = {"extra": "forbid", "strict": True}

    @model_validator(mode="after")
    def _validate_mode_routes(self) -> "TransmissionContract":
        route_ids = [route.id for route in self.routes]
        if len(route_ids) != len(set(route_ids)):
            raise ValueError("transmission routes must not repeat a route id")
        if self.mode == "local" and self.routes:
            raise ValueError("local transmission must not declare routes")
        if self.mode == "mediated" and not self.routes:
            raise ValueError("mediated transmission requires at least one route")
        return self


def _vector_route(**overrides: Any) -> dict[str, Any]:
    route: dict[str, Any] = {
        "id": "example.notes.read",
        "receiver": "example.notes",
        "protocol": "https",
        "phases": ["read"],
        "fields": [{"name": "note_id", "source": "argument"}],
    }
    route.update(overrides)
    return route


def _vector_mediated(**route_overrides: Any) -> dict[str, Any]:
    return {"mode": "mediated", "routes": [_vector_route(**route_overrides)]}


def _vector_read_capability(**overrides: Any) -> dict[str, Any]:
    capability: dict[str, Any] = {
        "id": "example.notes.read",
        "title": "Read one note",
        "description": "Read one note by its identifier.",
        "domains": ["external"],
        "effect": "read",
        "effect_scope": "world",
        "tool": "get_note",
        "requirements": {
            "authority": "read",
            "audience": ["private_internal", "team_internal"],
        },
        "exposure": "model",
        "inputs": [
            {
                "kind": "value",
                "semantic_field": "note_id",
                "argument_name": "note_id",
                "data_class": "operational_identifier",
                "accepted_origins": ["current_user", "world_resource"],
            }
        ],
        "produces": [
            {
                "result_path": ".note",
                "resource_type": "example.note",
                "output_name": "note",
                "data_class": "non_personal",
            }
        ],
    }
    capability.update(overrides)
    return capability


def _vector_write_capability(**overrides: Any) -> dict[str, Any]:
    capability = _vector_read_capability(
        id="example.notes.write",
        title="Write one note",
        description="Write one note in plugin-local state.",
        effect="write",
        effect_scope="internal_state",
        tool="write_note",
        requirements={
            "authority": "write_internal",
            "audience": ["private_internal", "team_internal"],
        },
        completion={"evidence": "none"},
    )
    capability.update(overrides)
    return capability


def _vector_prepared_capability(**overrides: Any) -> dict[str, Any]:
    capability = _vector_write_capability(
        effect="external_write",
        effect_scope="world",
        requirements={
            "authority": "write_external",
            "audience": ["private_internal", "team_internal"],
        },
        prepared_action={
            "preview_argument": "preview_only",
            "preview_value": True,
            "execute_value": False,
            "ttl_seconds": 900,
        },
        idempotency={
            "argument_name": "idempotency_key",
            "required_for_execution": True,
        },
        completion={
            "evidence": "declared",
            "receipts": ["example.note.created"],
            "basis": "confirmed_mutation",
            "targets": "single",
        },
    )
    capability.update(overrides)
    return capability


def _vector_reviewable_capability(**overrides: Any) -> dict[str, Any]:
    capability = _vector_prepared_capability(
        exposure="host",
        reviewable_action_id="example-delivery",
        non_callable_reason={
            "code": "prepared_execution_only",
            "safe_summary": "Execution is restricted to the prepared-action host.",
        },
    )
    capability.pop("prepared_action")
    capability.update(overrides)
    return capability


#: Shared capability cases. ``valid`` is whether ``CapabilityDescriptor``
#: validation accepts ``capability``; when it does not, ``error_contains`` is a
#: substring of the validation error text.
TRANSMISSION_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "legacy_capability_without_transmission",
        "capability": _vector_read_capability(),
        "valid": True,
        "error_contains": None,
    },
    {
        "name": "local_without_routes",
        "capability": _vector_read_capability(transmission={"mode": "local"}),
        "valid": True,
        "error_contains": None,
    },
    {
        "name": "mediated_read_route",
        "capability": _vector_read_capability(transmission=_vector_mediated()),
        "valid": True,
        "error_contains": None,
    },
    {
        "name": "mediated_route_with_explicit_empty_fields",
        "capability": _vector_read_capability(transmission=_vector_mediated(fields=[])),
        "valid": True,
        "error_contains": None,
    },
    {
        "name": "prepared_preview_and_execute_route",
        "capability": _vector_prepared_capability(
            transmission=_vector_mediated(
                id="example.notes.create",
                phases=["preview", "execute"],
            )
        ),
        "valid": True,
        "error_contains": None,
    },
    {
        "name": "reviewable_preview_route",
        "capability": _vector_reviewable_capability(
            transmission=_vector_mediated(
                id="example.notes.deliver",
                phases=["preview"],
            )
        ),
        "valid": True,
        "error_contains": None,
    },
    {
        "name": "mediated_without_routes",
        "capability": _vector_read_capability(transmission={"mode": "mediated", "routes": []}),
        "valid": False,
        "error_contains": "mediated transmission requires at least one route",
    },
    {
        "name": "local_with_routes",
        "capability": _vector_read_capability(transmission={**_vector_mediated(), "mode": "local"}),
        "valid": False,
        "error_contains": "local transmission must not declare routes",
    },
    {
        "name": "read_with_preview_phase",
        "capability": _vector_read_capability(transmission=_vector_mediated(phases=["preview"])),
        "valid": False,
        "error_contains": "must not declare transmission preview or execute phases",
    },
    {
        "name": "read_with_execute_phase",
        "capability": _vector_read_capability(transmission=_vector_mediated(phases=["execute"])),
        "valid": False,
        "error_contains": "must not declare transmission preview or execute phases",
    },
    {
        "name": "write_with_read_phase",
        "capability": _vector_write_capability(transmission=_vector_mediated(phases=["read"])),
        "valid": False,
        "error_contains": "must not declare a transmission read phase",
    },
    {
        "name": "preview_without_prepared_action",
        "capability": _vector_write_capability(transmission=_vector_mediated(phases=["preview"])),
        "valid": False,
        "error_contains": "preview phase requires a prepared_action or reviewable_action_id",
    },
    {
        "name": "duplicate_route_id",
        "capability": _vector_read_capability(
            transmission={
                "mode": "mediated",
                "routes": [_vector_route(), _vector_route()],
            }
        ),
        "valid": False,
        "error_contains": "transmission routes must not repeat a route id",
    },
    {
        "name": "duplicate_field_name",
        "capability": _vector_read_capability(
            transmission=_vector_mediated(
                fields=[
                    {"name": "note_id", "source": "argument"},
                    {"name": "note_id", "source": "resource"},
                ]
            )
        ),
        "valid": False,
        "error_contains": "transmission route fields must not repeat a field name",
    },
    {
        "name": "url_receiver",
        "capability": _vector_read_capability(
            transmission=_vector_mediated(receiver="https://example.test/notes")
        ),
        "valid": False,
        "error_contains": "receiver",
    },
    {
        "name": "boolean_max_calls",
        "capability": _vector_read_capability(transmission=_vector_mediated(max_calls=True)),
        "valid": False,
        "error_contains": "max_calls",
    },
    {
        "name": "unknown_route_key",
        "capability": _vector_read_capability(
            transmission=_vector_mediated(endpoint_url="https://example.test")
        ),
        "valid": False,
        "error_contains": "endpoint_url",
    },
    {
        "name": "duplicate_phase",
        "capability": _vector_read_capability(
            transmission=_vector_mediated(phases=["read", "read"])
        ),
        "valid": False,
        "error_contains": "transmission route phases must not contain duplicates",
    },
    {
        "name": "unknown_protocol",
        "capability": _vector_read_capability(transmission=_vector_mediated(protocol="ftp")),
        "valid": False,
        "error_contains": "protocol",
    },
)
