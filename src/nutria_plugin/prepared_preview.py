"""Conformance rule for the exact preview a preparation capability returns.

A prepared action freezes the preview ``arguments`` and later re-executes exactly that invocation, so
the preview must be a valid, complete call of the tool that echoes what the caller supplied. This
module is the single definition of that rule for plugin tests and for hosts: it is pure (no I/O) and
reports violations as stable codes. ``PREVIEW_CONFORMANCE_VECTORS`` are shared cases both sides run
against their own implementation so the two cannot drift.

Host-only concerns (personal-data restoration, host-resolved targets, risk arguments) stay in the
host; ``personal_arguments`` only lets a host state which values are checked for presence.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from typing import Any

from pydantic import BaseModel, Field, field_validator

from .artifacts import artifact_descriptor
from .capabilities import MAX_ARTIFACT_BYTES

HOST_CONTROL_SCHEMA_KEY = "x-nutria-host-control"

#: The only host-control markers the Host projects, and the top-level receipt field each binds.
HOST_CONTROL_RECEIPT_FIELDS: dict[str, str] = {
    "prepared_action.state_fingerprint": "state_fingerprint",
    "prepared_action.normalized_effect_fingerprint": "normalized_effect_fingerprint",
}

UNDECLARED = "undeclared_argument"
MISSING_REQUIRED = "missing_required_argument"
OMITTED = "supplied_argument_omitted"
CONTRADICTED = "supplied_argument_contradicted"
NOT_A_PREVIEW = "snapshot_is_not_a_preview"
MISSING_RECEIPT_FIELD = "missing_receipt_field"
EMPTY_RECEIPT_FIELD = "empty_receipt_field"
PREVIEW_ARTIFACT_CONTENT_FROZEN = "preview_artifact_content_frozen"


class PluginReceipt(BaseModel):
    """The top-level ``receipt`` object of a host-controlled preview.

    A capability whose input schema marks an argument with ``x-nutria-host-control`` must return
    the matching fingerprint in this object. The Host adds its own fields (for example
    ``policy_set_fingerprint`` or ``review_state``), so extra keys are preserved.
    """

    state_fingerprint: str | None = Field(default=None, min_length=1)
    normalized_effect_fingerprint: str | None = Field(default=None, min_length=1)

    model_config = {"extra": "allow"}

    @field_validator("state_fingerprint", "normalized_effect_fingerprint")
    @classmethod
    def _must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("a receipt fingerprint must not be blank")
        return value


class ReceiptBindingError(ValueError):
    """Raised when a preview receipt omits, blanks, or alters a bound receipt field."""

    def __init__(
        self,
        missing: Iterable[str] = (),
        empty: Iterable[str] = (),
        altered: Iterable[str] = (),
        *,
        context: str = "",
        reason: str = "",
    ) -> None:
        self.missing_fields = tuple(dict.fromkeys(missing))
        self.empty_fields = tuple(dict.fromkeys(empty))
        self.altered_fields = tuple(dict.fromkeys(altered))
        problems: list[str] = []
        if self.missing_fields:
            problems.append("missing " + ", ".join(self.missing_fields))
        if self.empty_fields:
            problems.append("empty " + ", ".join(self.empty_fields))
        if self.altered_fields:
            problems.append("altered " + ", ".join(self.altered_fields))
        detail = "; ".join(problems) or reason or "no bound receipt field was supplied"
        where = f"{context}: " if context else ""
        super().__init__(
            where
            + "preview receipt does not preserve declared host-control binding evidence: "
            + detail
            + "."
        )


def receipt_field_for_control(marker: Any) -> str | None:
    """The receipt field bound by one ``x-nutria-host-control`` marker, if the Host understands it."""
    return HOST_CONTROL_RECEIPT_FIELDS.get(str(marker or "").strip())


def _schema_properties(input_schema: Any) -> Mapping[str, Any]:
    if not isinstance(input_schema, Mapping):
        return {}
    properties = input_schema.get("properties")
    if isinstance(properties, Mapping):
        return properties
    for key in ("function", "inputSchema", "input_schema", "parameters"):
        nested = input_schema.get(key)
        if isinstance(nested, Mapping):
            found = _schema_properties(nested)
            if found:
                return found
    return {}


def _schema_metadata(input_schema: Any) -> Mapping[str, Any]:
    if not isinstance(input_schema, Mapping):
        return {}
    metadata = input_schema.get("metadata")
    if isinstance(metadata, Mapping):
        return metadata
    function = input_schema.get("function")
    if isinstance(function, Mapping):
        nested = function.get("metadata")
        if isinstance(nested, Mapping):
            return nested
    return {}


def required_receipt_fields(input_schema: Any) -> list[str]:
    """Receipt fields a preview must populate for one tool input schema.

    Both forms the Host understands are read: per-argument ``x-nutria-host-control`` markers and
    the projected ``metadata.host_control_bindings`` mapping.
    """
    fields: list[str] = []
    for descriptor in _schema_properties(input_schema).values():
        if isinstance(descriptor, Mapping):
            field = receipt_field_for_control(descriptor.get(HOST_CONTROL_SCHEMA_KEY))
            if field is not None:
                fields.append(field)
    bindings = _schema_metadata(input_schema).get("host_control_bindings")
    if isinstance(bindings, Mapping):
        for marker in bindings.values():
            field = receipt_field_for_control(marker)
            if field is not None:
                fields.append(field)
    return list(dict.fromkeys(fields))


def _preview_receipt(preview_result: Any) -> Mapping[str, Any] | None:
    if isinstance(preview_result, PluginReceipt):
        return preview_result.model_dump(exclude_none=True)
    if isinstance(preview_result, Mapping):
        receipt = preview_result.get("receipt")
        return receipt if isinstance(receipt, Mapping) else None
    receipt = getattr(preview_result, "receipt", None)
    if isinstance(receipt, PluginReceipt):
        return receipt.model_dump(exclude_none=True)
    return receipt if isinstance(receipt, Mapping) else None


def check_receipt_bindings(input_schema: Any, preview_result: Any) -> list[str]:
    """Return ``"<code>:<field>"`` violations; an empty list means every binding is populated."""
    required = required_receipt_fields(input_schema)
    if not required:
        return []
    receipt = _preview_receipt(preview_result)
    violations: list[str] = []
    for field in required:
        if not isinstance(receipt, Mapping) or field not in receipt:
            violations.append(f"{MISSING_RECEIPT_FIELD}:{field}")
        elif _is_unset(receipt[field]):
            violations.append(f"{EMPTY_RECEIPT_FIELD}:{field}")
    return violations


def assert_receipt_bindings(input_schema: Any, preview_result: Any) -> None:
    """Raise :class:`ReceiptBindingError` naming every missing or empty bound receipt field."""
    required = required_receipt_fields(input_schema)
    if not required:
        return
    receipt = _preview_receipt(preview_result)
    missing: list[str] = []
    empty: list[str] = []
    for field in required:
        if not isinstance(receipt, Mapping) or field not in receipt:
            missing.append(field)
        elif _is_unset(receipt[field]):
            empty.append(field)
    if missing or empty:
        raise ReceiptBindingError(missing, empty)


def _tool_name(tool: Any) -> str:
    if isinstance(tool, Mapping):
        return str(tool.get("name") or "")
    return str(getattr(tool, "name", "") or "")


def _tool_schema(tool: Any) -> Mapping[str, Any]:
    if isinstance(tool, Mapping):
        for key in ("inputSchema", "input_schema", "parameters", "schema"):
            value = tool.get(key)
            if isinstance(value, Mapping):
                return value
        return tool if "properties" in tool else {}
    for attribute in ("parameters", "inputSchema", "input_schema", "schema"):
        value = getattr(tool, attribute, None)
        if isinstance(value, Mapping):
            return value
    return {}


def host_controlled_tools(tools: Iterable[Any]) -> list[tuple[str, Mapping[str, Any]]]:
    """``(name, input_schema)`` for every server tool that declares a host-control binding."""
    found: list[tuple[str, Mapping[str, Any]]] = []
    for tool in tools:
        schema = _tool_schema(tool)
        if required_receipt_fields(schema):
            found.append((_tool_name(tool), schema))
    return found


def assert_server_receipt_bindings(
    tools: Iterable[Any],
    previews: Mapping[str, Any],
) -> int:
    """Check every host-controlled tool of an MCP server against its preview result.

    ``tools`` is any iterable of MCP tool objects or mappings (``name`` plus a schema under
    ``parameters``/``inputSchema``); ``previews`` maps tool name to the exact preview payload.
    Returns the number of tools checked.
    """
    checked = 0
    for name, schema in host_controlled_tools(tools):
        if name not in previews:
            raise ReceiptBindingError(
                context=f"tool {name!r}",
                reason="no preview result was supplied",
            )
        try:
            assert_receipt_bindings(schema, previews[name])
        except ReceiptBindingError as exc:
            raise ReceiptBindingError(
                exc.missing_fields,
                exc.empty_fields,
                exc.altered_fields,
                context=f"tool {name!r}",
            ) from exc
        checked += 1
    return checked


def _host_receipt(tool_result_like: Any) -> Mapping[str, Any]:
    if isinstance(tool_result_like, PluginReceipt):
        return tool_result_like.model_dump(exclude_none=True)
    if isinstance(tool_result_like, Mapping):
        receipt = tool_result_like.get("receipt")
        if isinstance(receipt, Mapping):
            return receipt
        data = tool_result_like.get("data")
        if isinstance(data, Mapping) and isinstance(data.get("receipt"), Mapping):
            return data["receipt"]
        return {}
    receipt = getattr(tool_result_like, "receipt", None)
    if isinstance(receipt, PluginReceipt):
        return receipt.model_dump(exclude_none=True)
    if isinstance(receipt, Mapping):
        return receipt
    data = getattr(tool_result_like, "data", None)
    if isinstance(data, Mapping) and isinstance(data.get("receipt"), Mapping):
        return data["receipt"]
    return {}


def assert_host_preserves_receipt(
    tool_result_like: Any,
    provider_payload: Mapping[str, Any] | None = None,
    *,
    input_schema: Mapping[str, Any] | None = None,
) -> None:
    """Assert a Host adapter result still exposes the receipt a provider preview returned.

    ``provider_payload`` is the exact preview payload a conformance vector produces; when an
    ``input_schema`` is also given, only the fields it binds are required. Without a schema every
    non-empty field of the provider receipt is required. ``tool_result_like`` may be a mapping or
    an object with a ``receipt`` attribute or a ``data`` mapping (the Host ``ToolResult`` shape).
    No Host import is used.
    """
    provider_receipt = _preview_receipt(provider_payload) or {}
    if input_schema is not None:
        expected = required_receipt_fields(input_schema)
    elif provider_payload is not None:
        if not provider_receipt:
            raise ReceiptBindingError(
                context="host adapter",
                reason="the provider payload has no receipt to preserve",
            )
        expected = list(provider_receipt)
    else:
        raise ValueError(
            "assert_host_preserves_receipt needs a provider payload or an input schema"
        )
    host_receipt = _host_receipt(tool_result_like)
    missing: list[str] = []
    empty: list[str] = []
    altered: list[str] = []
    for field in expected:
        if field not in host_receipt:
            missing.append(field)
        elif _is_unset(host_receipt[field]):
            empty.append(field)
        elif field in provider_receipt and host_receipt[field] != provider_receipt[field]:
            altered.append(field)
    if missing or empty or altered:
        raise ReceiptBindingError(
            missing,
            empty,
            altered,
            context="host adapter",
        )


def _contains(prepared: Any, explicit: Any) -> bool:
    """Provider-added subfields are allowed; contradictory supplied data is not."""
    if isinstance(explicit, dict):
        return isinstance(prepared, dict) and all(
            key in prepared and _contains(prepared[key], value) for key, value in explicit.items()
        )
    if isinstance(explicit, list):
        return (
            isinstance(prepared, list)
            and len(prepared) == len(explicit)
            and all(_contains(p, e) for p, e in zip(prepared, explicit, strict=True))
        )
    return prepared == explicit


def _is_unset(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _artifact_input_arguments(capability: Mapping[str, Any]) -> dict[str, bool]:
    """Artifact-spec input argument names, mapped to whether the input carries many files."""
    found: dict[str, bool] = {}
    for binding in capability.get("inputs") or ():
        if not isinstance(binding, Mapping):
            continue
        resource_type = binding.get("resource_type")
        if (
            binding.get("kind") == "resource"
            and getattr(resource_type, "value", resource_type) == "artifact"
            and binding.get("artifact") is not None
        ):
            found[str(binding.get("argument_name") or "")] = bool(binding.get("many"))
    found.pop("", None)
    return found


def _contains_artifact_content(value: Any) -> bool:
    if isinstance(value, Mapping):
        return "content_base64" in value or any(
            _contains_artifact_content(item) for item in value.values()
        )
    if isinstance(value, list):
        return any(_contains_artifact_content(item) for item in value)
    return False


def _artifact_descriptor_equal(prepared: Any, explicit: Any) -> bool:
    try:
        return artifact_descriptor(prepared) == artifact_descriptor(explicit)
    except ValueError:
        return False


def _artifact_descriptors_equal(prepared: Any, explicit: Any) -> bool:
    """A list-valued artifact input compares element-wise: another order or count is a change."""
    if not isinstance(prepared, list) or not isinstance(explicit, list):
        return False
    if len(prepared) != len(explicit):
        return False
    return all(
        _artifact_descriptor_equal(prepared_item, explicit_item)
        for prepared_item, explicit_item in zip(prepared, explicit, strict=True)
    )


def check_prepared_preview(
    capability: Mapping[str, Any],
    input_schema: Mapping[str, Any],
    requested: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    *,
    personal_arguments: Collection[str] = (),
) -> list[str]:
    """Return ``"<code>:<argument>"`` violations; an empty list means the preview conforms."""
    properties = input_schema.get("properties") or {}
    prepared = capability.get("prepared_action") or {}
    idempotency = capability.get("idempotency") or {}
    preview_argument = str(prepared.get("preview_argument") or "")
    controls = {preview_argument, str(idempotency.get("argument_name") or "")} - {""}
    controls.update(
        name
        for name, descriptor in properties.items()
        if isinstance(descriptor, Mapping) and descriptor.get(HOST_CONTROL_SCHEMA_KEY)
    )
    artifact_arguments = _artifact_input_arguments(capability)
    provider_defaults = set(capability.get("provider_default_arguments") or ())
    violations: list[str] = []
    if preview_argument and snapshot.get(preview_argument) != prepared.get("preview_value"):
        violations.append(f"{NOT_A_PREVIEW}:{preview_argument}")
    violations += [f"{UNDECLARED}:{name}" for name in sorted(set(snapshot) - set(properties))]
    required = set(input_schema.get("required") or ()) - controls
    violations += [f"{MISSING_REQUIRED}:{name}" for name in sorted(required - set(snapshot))]
    personal = set(personal_arguments)
    for name, explicit in requested.items():
        if name in controls:
            continue
        if name in provider_defaults and _is_unset(explicit):
            continue
        if name not in snapshot:
            violations.append(f"{OMITTED}:{name}")
        elif name in artifact_arguments:
            echoed = snapshot[name]
            if _contains_artifact_content(echoed):
                violations.append(f"{PREVIEW_ARTIFACT_CONTENT_FROZEN}:{name}")
            compare = (
                _artifact_descriptors_equal
                if artifact_arguments[name]
                else _artifact_descriptor_equal
            )
            if not compare(echoed, explicit):
                violations.append(f"{CONTRADICTED}:{name}")
        elif name not in personal and not _contains(snapshot[name], explicit):
            violations.append(f"{CONTRADICTED}:{name}")
    return violations


_CAPABILITY = {
    "prepared_action": {"preview_argument": "preview_only", "preview_value": True},
    "idempotency": {"argument_name": "idempotency_key"},
    "provider_default_arguments": ["fecha"],
}
_SCHEMA = {
    "properties": {
        "recipient": {"type": "string"},
        "fecha": {"type": "string"},
        "note": {"type": "string"},
        "preview_only": {"type": "boolean"},
        "idempotency_key": {"type": "string"},
    },
    "required": ["recipient"],
}
_ARTIFACT_CAPABILITY = {
    "prepared_action": {"preview_argument": "preview_only", "preview_value": True},
    "inputs": [
        {
            "kind": "resource",
            "resource_type": "artifact",
            "argument_name": "attachment",
            "artifact": {
                "media_types": ["application/pdf"],
                "max_bytes": MAX_ARTIFACT_BYTES,
                "delivery": "inline_base64",
            },
        }
    ],
}
_ARTIFACT_SCHEMA = {
    "properties": {"attachment": {"type": "object"}, "preview_only": {"type": "boolean"}},
    "required": ["attachment"],
}
_ARTIFACT_DESCRIPTOR = {
    "artifact_ref": "artifact:example",
    "sha256": "a" * 64,
    "media_type": "application/pdf",
    "byte_size": 5,
    "name": "label.pdf",
}
_ARTIFACT_MANY_CAPABILITY = {
    "prepared_action": {"preview_argument": "preview_only", "preview_value": True},
    "inputs": [
        {
            "kind": "resource",
            "resource_type": "artifact",
            "argument_name": "attachments",
            "many": True,
            "artifact": {
                "media_types": ["application/pdf"],
                "max_bytes": MAX_ARTIFACT_BYTES,
                "delivery": "inline_base64",
                "max_items": 5,
            },
        }
    ],
}
_ARTIFACT_MANY_SCHEMA = {
    "properties": {"attachments": {"type": "array"}, "preview_only": {"type": "boolean"}},
    "required": ["attachments"],
}
_ARTIFACT_DESCRIPTOR_TWO = {
    "artifact_ref": "artifact:example-2",
    "sha256": "b" * 64,
    "media_type": "application/pdf",
    "byte_size": 7,
    "name": "invoice.pdf",
}

#: Shared cases: ``violations`` is the exact expected result of ``check_prepared_preview``.
PREVIEW_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "echoes_supplied_values",
        "capability": _CAPABILITY,
        "schema": _SCHEMA,
        "requested": {"recipient": "Ana", "preview_only": True},
        "snapshot": {"recipient": "Ana", "preview_only": True},
        "violations": [],
    },
    {
        "name": "provider_default_fills_an_empty_argument",
        "capability": _CAPABILITY,
        "schema": _SCHEMA,
        "requested": {"recipient": "Ana", "fecha": "", "preview_only": True},
        "snapshot": {"recipient": "Ana", "fecha": "21/10/2026", "preview_only": True},
        "violations": [],
    },
    {
        "name": "provider_default_never_overrides_a_supplied_value",
        "capability": _CAPABILITY,
        "schema": _SCHEMA,
        "requested": {"recipient": "Ana", "fecha": "22/10/2026", "preview_only": True},
        "snapshot": {"recipient": "Ana", "fecha": "21/10/2026", "preview_only": True},
        "violations": ["supplied_argument_contradicted:fecha"],
    },
    {
        "name": "undeclared_default_stays_strict_when_empty",
        "capability": _CAPABILITY,
        "schema": _SCHEMA,
        "requested": {"recipient": "Ana", "note": "", "preview_only": True},
        "snapshot": {"recipient": "Ana", "note": "x", "preview_only": True},
        "violations": ["supplied_argument_contradicted:note"],
    },
    {
        "name": "supplied_empty_argument_must_not_vanish",
        "capability": _CAPABILITY,
        "schema": _SCHEMA,
        "requested": {"recipient": "Ana", "note": "", "preview_only": True},
        "snapshot": {"recipient": "Ana", "preview_only": True},
        "violations": ["supplied_argument_omitted:note"],
    },
    {
        "name": "api_parameter_names_are_not_tool_arguments",
        "capability": _CAPABILITY,
        "schema": _SCHEMA,
        "requested": {"recipient": "Ana", "preview_only": True},
        "snapshot": {"idRecipient": "Ana", "preview_only": True},
        "violations": [
            "undeclared_argument:idRecipient",
            "missing_required_argument:recipient",
            "supplied_argument_omitted:recipient",
        ],
    },
    {
        "name": "snapshot_must_be_a_preview",
        "capability": _CAPABILITY,
        "schema": _SCHEMA,
        "requested": {"recipient": "Ana", "preview_only": True},
        "snapshot": {"recipient": "Ana", "preview_only": False},
        "violations": ["snapshot_is_not_a_preview:preview_only"],
    },
    {
        "name": "artifact_preview_echoes_descriptor_without_content",
        "capability": _ARTIFACT_CAPABILITY,
        "schema": _ARTIFACT_SCHEMA,
        "requested": {
            "attachment": {**_ARTIFACT_DESCRIPTOR, "content_base64": "JVBERi0="},
            "preview_only": True,
        },
        "snapshot": {"attachment": _ARTIFACT_DESCRIPTOR, "preview_only": True},
        "violations": [],
    },
    {
        "name": "artifact_preview_must_not_freeze_content",
        "capability": _ARTIFACT_CAPABILITY,
        "schema": _ARTIFACT_SCHEMA,
        "requested": {
            "attachment": {**_ARTIFACT_DESCRIPTOR, "content_base64": "JVBERi0="},
            "preview_only": True,
        },
        "snapshot": {
            "attachment": {**_ARTIFACT_DESCRIPTOR, "content_base64": "JVBERi0="},
            "preview_only": True,
        },
        "violations": [f"{PREVIEW_ARTIFACT_CONTENT_FROZEN}:attachment"],
    },
    {
        "name": "artifact_preview_descriptor_change_is_contradicted",
        "capability": _ARTIFACT_CAPABILITY,
        "schema": _ARTIFACT_SCHEMA,
        "requested": {
            "attachment": {**_ARTIFACT_DESCRIPTOR, "content_base64": "JVBERi0="},
            "preview_only": True,
        },
        "snapshot": {
            "attachment": {**_ARTIFACT_DESCRIPTOR, "sha256": "b" * 64},
            "preview_only": True,
        },
        "violations": [f"{CONTRADICTED}:attachment"],
    },
    {
        "name": "artifact_many_preview_echoes_descriptors_without_content",
        "capability": _ARTIFACT_MANY_CAPABILITY,
        "schema": _ARTIFACT_MANY_SCHEMA,
        "requested": {
            "attachments": [
                {**_ARTIFACT_DESCRIPTOR, "content_base64": "JVBERi0="},
                {**_ARTIFACT_DESCRIPTOR_TWO, "content_base64": "JVBERi0x"},
            ],
            "preview_only": True,
        },
        "snapshot": {
            "attachments": [_ARTIFACT_DESCRIPTOR, _ARTIFACT_DESCRIPTOR_TWO],
            "preview_only": True,
        },
        "violations": [],
    },
    {
        "name": "artifact_many_preview_reordered_is_contradicted",
        "capability": _ARTIFACT_MANY_CAPABILITY,
        "schema": _ARTIFACT_MANY_SCHEMA,
        "requested": {
            "attachments": [
                {**_ARTIFACT_DESCRIPTOR, "content_base64": "JVBERi0="},
                {**_ARTIFACT_DESCRIPTOR_TWO, "content_base64": "JVBERi0x"},
            ],
            "preview_only": True,
        },
        "snapshot": {
            "attachments": [_ARTIFACT_DESCRIPTOR_TWO, _ARTIFACT_DESCRIPTOR],
            "preview_only": True,
        },
        "violations": [f"{CONTRADICTED}:attachments"],
    },
    {
        "name": "artifact_many_preview_extra_element_is_contradicted",
        "capability": _ARTIFACT_MANY_CAPABILITY,
        "schema": _ARTIFACT_MANY_SCHEMA,
        "requested": {
            "attachments": [
                {**_ARTIFACT_DESCRIPTOR, "content_base64": "JVBERi0="},
                {**_ARTIFACT_DESCRIPTOR_TWO, "content_base64": "JVBERi0x"},
            ],
            "preview_only": True,
        },
        "snapshot": {
            "attachments": [_ARTIFACT_DESCRIPTOR, _ARTIFACT_DESCRIPTOR_TWO, _ARTIFACT_DESCRIPTOR],
            "preview_only": True,
        },
        "violations": [f"{CONTRADICTED}:attachments"],
    },
    {
        "name": "artifact_many_preview_must_not_freeze_content",
        "capability": _ARTIFACT_MANY_CAPABILITY,
        "schema": _ARTIFACT_MANY_SCHEMA,
        "requested": {
            "attachments": [
                {**_ARTIFACT_DESCRIPTOR, "content_base64": "JVBERi0="},
                {**_ARTIFACT_DESCRIPTOR_TWO, "content_base64": "JVBERi0x"},
            ],
            "preview_only": True,
        },
        "snapshot": {
            "attachments": [
                _ARTIFACT_DESCRIPTOR,
                {**_ARTIFACT_DESCRIPTOR_TWO, "content_base64": "JVBERi0x"},
            ],
            "preview_only": True,
        },
        "violations": [f"{PREVIEW_ARTIFACT_CONTENT_FROZEN}:attachments"],
    },
)

_RECEIPT_SCHEMA = {
    "properties": {
        "preview_only": {"type": "boolean"},
        "expected_state_fingerprint": {
            "type": "string",
            HOST_CONTROL_SCHEMA_KEY: "prepared_action.state_fingerprint",
        },
        "expected_normalized_effect_fingerprint": {
            "type": "string",
            HOST_CONTROL_SCHEMA_KEY: "prepared_action.normalized_effect_fingerprint",
        },
    },
    "metadata": {
        "host_control_bindings": {
            "expected_state_fingerprint": "prepared_action.state_fingerprint",
            "expected_normalized_effect_fingerprint": (
                "prepared_action.normalized_effect_fingerprint"
            ),
        }
    },
}

#: Shared receipt cases: ``violations`` is the exact result of ``check_receipt_bindings``.
RECEIPT_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "host_control_receipt_present",
        "schema": _RECEIPT_SCHEMA,
        "snapshot": {
            "preview_only": True,
            "receipt": {
                "state_fingerprint": "state-abc",
                "normalized_effect_fingerprint": "effect-xyz",
            },
        },
        "violations": [],
    },
    {
        "name": "host_control_receipt_absent",
        "schema": _RECEIPT_SCHEMA,
        "snapshot": {"preview_only": True},
        "violations": [
            "missing_receipt_field:state_fingerprint",
            "missing_receipt_field:normalized_effect_fingerprint",
        ],
    },
    {
        "name": "host_control_receipt_field_empty",
        "schema": _RECEIPT_SCHEMA,
        "snapshot": {
            "preview_only": True,
            "receipt": {
                "state_fingerprint": "",
                "normalized_effect_fingerprint": "   ",
            },
        },
        "violations": [
            "empty_receipt_field:state_fingerprint",
            "empty_receipt_field:normalized_effect_fingerprint",
        ],
    },
    {
        "name": "host_control_metadata_binding_alone_is_enough",
        "schema": {
            "properties": {"preview_only": {"type": "boolean"}},
            "metadata": {
                "host_control_bindings": {
                    "expected_state_fingerprint": "prepared_action.state_fingerprint"
                }
            },
        },
        "snapshot": {"preview_only": True, "receipt": {"state_fingerprint": "state-abc"}},
        "violations": [],
    },
)
