"""MCP result normalization and declared-output conformance helpers.

These helpers intentionally do not import the MCP package. Plugin tests and
Nutria hosts can pass protocol values they already received while the SDK keeps
one definition of the payload against which manifest ``result_path`` bindings
are evaluated.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from typing import Any

from .artifacts import ArtifactError, artifact_output, verify_artifact_output
from .operation_facts import OperationFacts, extract_operation_facts


class MCPResultContractError(ValueError):
    """Raised when a successful MCP result violates declared output bindings."""


def _decode_json_container(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    try:
        decoded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return value
    return decoded if isinstance(decoded, dict | list) else value


def normalize_mcp_result(
    *,
    structured_content: Any = None,
    text_content: str | None = None,
) -> Any:
    """Return the canonical provider payload from an MCP tool response.

    Structured content is authoritative. FastMCP wraps tools annotated as
    returning ``str`` in an exact ``{"result": <string>}`` object; when that
    scalar is a complete JSON object or array, it represents the tool payload
    and is safely unwrapped. All other structured objects are preserved.
    """

    if structured_content is not None:
        if isinstance(structured_content, Mapping) and set(structured_content) == {"result"}:
            decoded = _decode_json_container(structured_content.get("result"))
            if isinstance(decoded, dict | list):
                return decoded
        return structured_content
    return _decode_json_container(text_content or "")


def project_result_path(payload: Any, result_path: str) -> Any:
    """Resolve one manifest result path or raise a conformance error."""

    declared_path = str(result_path or "").strip()
    if not declared_path:
        raise MCPResultContractError("declared output is missing result_path")
    if declared_path == "$":
        return payload
    if not declared_path.startswith("."):
        raise MCPResultContractError(f"invalid declared output path: {declared_path}")

    current = payload
    for part in declared_path[1:].split("."):
        if not part or not isinstance(current, Mapping) or part not in current:
            raise MCPResultContractError(
                f"declared output path did not materialize: {declared_path}"
            )
        current = current[part]
    if current is None:
        raise MCPResultContractError(
            f"declared output path did not materialize: {declared_path}"
        )
    return current


def validate_declared_outputs(
    payload: Any,
    produces: Iterable[Mapping[str, Any]],
) -> None:
    """Assert that every declared output exists with compatible cardinality."""

    for binding in produces:
        value = project_result_path(payload, str(binding.get("result_path") or ""))
        many = bool(binding.get("many"))
        if many and not isinstance(value, list):
            raise MCPResultContractError(
                f"declared many output is not a list: {binding.get('result_path')}"
            )
        spec = binding.get("artifact")
        if spec is not None and value is not None:
            for item in value if many else [value]:
                try:
                    verify_artifact_output(item, spec)
                except (ArtifactError, ValueError) as exc:
                    raise MCPResultContractError(str(exc)) from exc


def validate_capability_result(
    capability: Mapping[str, Any],
    *,
    structured_content: Any = None,
    text_content: str | None = None,
) -> Any:
    """Normalize an MCP result and validate one capability's output contract."""

    payload = normalize_mcp_result(
        structured_content=structured_content,
        text_content=text_content,
    )
    validate_declared_outputs(payload, capability.get("produces") or ())
    facts = extract_operation_facts(payload)
    if facts is not None:
        validate_operation_facts(capability, facts)
    return payload


def validate_operation_facts(capability: Mapping[str, Any], facts: OperationFacts) -> None:
    """Assert that reported facts are consistent with the capability's completion contract.

    This is the SDK-side proof that a declared completion can actually be produced: a
    handler that confirms a mutation must carry every declared receipt, and the facts must
    match the declared basis. It never concludes ``completed`` (the host classifier does).
    """

    completion = capability.get("completion") or {}
    evidence = completion.get("evidence")
    receipts = set(completion.get("receipts") or ())
    reported = set(facts.receipt_kinds)
    if capability.get("effect") == "read":
        if reported or facts.mutation != "none":
            raise MCPResultContractError("read capabilities cannot report receipts or mutations")
        return
    if evidence == "none":
        if reported:
            raise MCPResultContractError(
                "capability declares no completion evidence but reported receipts: "
                + ", ".join(sorted(reported))
            )
        return
    undeclared = reported - receipts
    if undeclared:
        raise MCPResultContractError(
            "reported receipts not declared by the capability: " + ", ".join(sorted(undeclared))
        )
    if facts.mutation != "confirmed":
        return
    missing = receipts - reported
    if missing:
        raise MCPResultContractError(
            "confirmed mutation is missing declared receipts: " + ", ".join(sorted(missing))
        )
    basis = completion.get("basis")
    if basis == "verified_readback" and facts.verification != "verified":
        raise MCPResultContractError("verified_readback basis requires verification 'verified'")
    if basis == "delivery_confirmation" and facts.phase != "delivered":
        raise MCPResultContractError("delivery_confirmation basis requires phase 'delivered'")
    if completion.get("targets") == "all_requested" and facts.partial:
        raise MCPResultContractError("all_requested targets cannot be confirmed while partial")


_VALID_ARTIFACT_OUTPUT = artifact_output("label.pdf", "application/pdf", b"%PDF-")
_WRONG_SHA_ARTIFACT_OUTPUT = {
    **_VALID_ARTIFACT_OUTPUT,
    "sha256": "0" * 64,
}
_WRONG_SIZE_ARTIFACT_OUTPUT = {
    **_VALID_ARTIFACT_OUTPUT,
    "byte_size": _VALID_ARTIFACT_OUTPUT["byte_size"] + 1,
}
_TOO_LARGE_ARTIFACT_OUTPUT = artifact_output("label.pdf", "application/pdf", b"%PDF-")
_MISSING_CONTENT_ARTIFACT_OUTPUT = {
    key: value
    for key, value in _VALID_ARTIFACT_OUTPUT.items()
    if key != "content_base64"
}

#: Shared output cases for plugin and Host validators. ``expected_error`` is a stable message.
ARTIFACT_OUTPUT_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "valid_artifact_output",
        "capability": {
            "produces": [
                {
                    "result_path": ".file",
                    "resource_type": "artifact",
                    "artifact": {"media_types": ["application/pdf"], "max_bytes": 5, "delivery": "inline_base64"},
                }
            ]
        },
        "payload": {"file": _VALID_ARTIFACT_OUTPUT},
        "expected_error": None,
    },
    {
        "name": "artifact_output_wrong_sha256",
        "capability": {
            "produces": [
                {
                    "result_path": ".file",
                    "resource_type": "artifact",
                    "artifact": {"media_types": ["application/pdf"], "max_bytes": 5, "delivery": "inline_base64"},
                }
            ]
        },
        "payload": {"file": _WRONG_SHA_ARTIFACT_OUTPUT},
        "expected_error": "artifact sha256 does not match its content",
    },
    {
        "name": "artifact_output_wrong_size",
        "capability": {
            "produces": [
                {
                    "result_path": ".file",
                    "resource_type": "artifact",
                    "artifact": {"media_types": ["application/pdf"], "max_bytes": 6, "delivery": "inline_base64"},
                }
            ]
        },
        "payload": {"file": _WRONG_SIZE_ARTIFACT_OUTPUT},
        "expected_error": "artifact byte_size does not match its content",
    },
    {
        "name": "artifact_output_too_large",
        "capability": {
            "produces": [
                {
                    "result_path": ".file",
                    "resource_type": "artifact",
                    "artifact": {"media_types": ["application/pdf"], "max_bytes": 4, "delivery": "inline_base64"},
                }
            ]
        },
        "payload": {"file": _TOO_LARGE_ARTIFACT_OUTPUT},
        "expected_error": "artifact exceeds the declared max_bytes",
    },
    {
        "name": "artifact_output_missing_content",
        "capability": {
            "produces": [
                {
                    "result_path": ".file",
                    "resource_type": "artifact",
                    "artifact": {"media_types": ["application/pdf"], "max_bytes": 5, "delivery": "inline_base64"},
                }
            ]
        },
        "payload": {"file": _MISSING_CONTENT_ARTIFACT_OUTPUT},
        "expected_error": "artifact is missing content_base64",
    },
)
