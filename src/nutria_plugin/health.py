"""Connection health: the Host's generic per-account monitor contract.

A plugin that declares ``health`` in its manifest exposes one cheap, read-only MCP tool that reports
whether its connection can be used. The Host polls it per account and shows the result to operators
and to the agent. Health is a fact, never an authorization: the Host does not block a capability
because the last observation was bad.

The health tool must:

* be declared as a capability tool in the same manifest;
* be read-only and cheap (one bounded check, no full synchronisation or backfill);
* perform no mutation, including marking messages read or sending anything;
* never retry a rejected login aggressively: repeated failed logins lock provider accounts;
* return ``reauthentication_required`` when the provider rejects the credentials;
* return ``unreachable`` when the network or the provider endpoint fails;
* return ``misconfigured`` when required settings or secrets are missing;
* never put a secret in ``detail``, ``human_action`` or ``facts``. ``detail`` is shown to the model.

:func:`connection_health` builds the wire object and :func:`parse_connection_health` reads it back.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from .capabilities import TOOL_NAME_PATTERN

ConnectionHealthState = Literal[
    "ok",
    "degraded",
    "reauthentication_required",
    "unreachable",
    "misconfigured",
]

#: Stable error code for a health object that does not match :class:`ConnectionHealth`.
CONNECTION_HEALTH_MALFORMED = "CONNECTION_HEALTH_MALFORMED"

ConnectionHealthErrorCode = Literal["CONNECTION_HEALTH_MALFORMED"]

#: Maximum length of ``detail`` and ``human_action``.
MAX_HEALTH_TEXT_LENGTH = 500

#: Maximum number of flat provider facts in one observation.
MAX_HEALTH_FACTS = 32

#: Default polling interval when the manifest does not declare one.
DEFAULT_HEALTH_INTERVAL_SECONDS = 900

#: Bounds of ``health.interval_seconds``. Below one minute the check is not cheap.
MIN_HEALTH_INTERVAL_SECONDS = 60
MAX_HEALTH_INTERVAL_SECONDS = 86_400


class HealthSpec(BaseModel):
    """Manifest declaration of the connection health tool.

    ``tool`` is the exact MCP tool name, using the same pattern as capability tool names. The Host
    polls it every ``interval_seconds`` and expects a :class:`ConnectionHealth` object.
    """

    tool: str = Field(..., pattern=TOOL_NAME_PATTERN)
    interval_seconds: int = Field(
        default=DEFAULT_HEALTH_INTERVAL_SECONDS,
        ge=MIN_HEALTH_INTERVAL_SECONDS,
        le=MAX_HEALTH_INTERVAL_SECONDS,
    )

    model_config = {"extra": "forbid"}


HealthFact = str | int | float | bool | list[str] | None


class ConnectionHealth(BaseModel):
    """One observation of one account's connection.

    ``detail`` is model-safe text: state what is wrong without tokens, passwords, full headers or
    personal data. ``human_action`` tells an operator what to do, or stays ``None`` when nobody has
    to act. ``facts`` carries flat, non-secret provider details (an account label, a token expiry
    timestamp, an HTTP status).
    """

    state: ConnectionHealthState
    checked_at: datetime
    detail: str = Field(..., max_length=MAX_HEALTH_TEXT_LENGTH)
    human_action: str | None = Field(default=None, max_length=MAX_HEALTH_TEXT_LENGTH)
    facts: dict[str, HealthFact] = Field(default_factory=dict)

    model_config = {"extra": "forbid"}

    @field_validator("checked_at")
    @classmethod
    def _require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("checked_at must be a timezone-aware datetime")
        return value.astimezone(UTC)

    @field_validator("facts")
    @classmethod
    def _validate_facts(cls, value: dict[str, HealthFact]) -> dict[str, HealthFact]:
        if len(value) > MAX_HEALTH_FACTS:
            raise ValueError(f"facts must contain at most {MAX_HEALTH_FACTS} keys")
        for key, item in value.items():
            if isinstance(item, list) and (
                key != "guarantees"
                or len(item) > 64
                or len(set(item)) != len(item)
                or any(
                    not word or word != word.strip() or len(word) > 200 or not word.isprintable()
                    for word in item
                )
            ):
                raise ValueError("Only guarantees may carry a bounded list of distinct labels")
            if isinstance(item, float) and not math.isfinite(item):
                raise ValueError(f"fact {key!r} must be a finite number")
        return value


class ConnectionHealthError(ValueError):
    """A health object that breaks the contract. ``code`` is stable."""

    def __init__(self, code: ConnectionHealthErrorCode, message: str) -> None:
        self._code = code
        super().__init__(message)

    @property
    def code(self) -> ConnectionHealthErrorCode:
        return self._code


def _malformed_message(error: ValidationError) -> str:
    """Describe invalid fields by name, never by value (values may carry secrets)."""

    problems: list[str] = []
    for item in error.errors():
        location = ".".join(str(part) for part in item["loc"]) or "<root>"
        problems.append(f"{location}: {item['msg']}")
    return "connection health payload is malformed: " + "; ".join(problems)


def _validated(payload: Any) -> ConnectionHealth:
    try:
        return ConnectionHealth.model_validate(payload)
    except ValidationError as exc:
        raise ConnectionHealthError(CONNECTION_HEALTH_MALFORMED, _malformed_message(exc)) from exc


def connection_health(
    state: ConnectionHealthState,
    detail: str,
    *,
    human_action: str | None = None,
    facts: Mapping[str, HealthFact] | None = None,
) -> dict[str, Any]:
    """Build the wire object a health tool returns, with ``checked_at`` set to now (UTC)."""

    payload = {
        "state": state,
        "checked_at": datetime.now(UTC),
        "detail": detail,
        "human_action": human_action,
        "facts": dict(facts or {}),
    }
    return _validated(payload).model_dump(mode="json")


def parse_connection_health(value: Any) -> ConnectionHealth:
    """Validate a health object received from a plugin (for the Host).

    ``value`` is the decoded object (a mapping or an already validated model) or the JSON object
    text that carries it. Malformed input raises :class:`ConnectionHealthError` with code
    ``CONNECTION_HEALTH_MALFORMED``; the message names the invalid fields and never echoes values.
    """

    if isinstance(value, ConnectionHealth):
        return value
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="python")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ConnectionHealthError(
                CONNECTION_HEALTH_MALFORMED,
                "connection health payload is malformed: expected a JSON object",
            ) from exc
    if not isinstance(value, Mapping):
        raise ConnectionHealthError(
            CONNECTION_HEALTH_MALFORMED,
            "connection health payload is malformed: expected an object",
        )
    return _validated(dict(value))
