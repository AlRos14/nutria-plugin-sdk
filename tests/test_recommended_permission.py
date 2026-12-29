"""``capability.recommended_permission``: a plugin recommendation, never a grant."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

import nutria_plugin
from nutria_plugin import (
    CapabilityDescriptor,
    PluginManifest,
    RecommendedPermission,
)

FIXTURES = Path(__file__).parent / "fixtures"


def _write_capability(**overrides):  # type: ignore[no-untyped-def]
    payload = {
        "id": "acme.notes.save",
        "title": "Save a note",
        "description": "Save one draft note in the plugin's own records.",
        "domains": ["products"],
        "effect": "write",
        "effect_scope": "internal_state",
        "tool": "save_note",
        "requirements": {
            "authority": "write_internal",
            "audience": ["private_internal", "team_internal"],
        },
        "exposure": "model",
        "completion": {"evidence": "none"},
        "inputs": [
            {
                "kind": "value",
                "semantic_field": "text",
                "argument_name": "text",
                "data_class": "personal_content",
                "accepted_origins": ["current_user", "world_resource"],
            }
        ],
    }
    payload.update(overrides)
    return payload


def _prepared_contracts():  # type: ignore[no-untyped-def]
    return {
        "prepared_action": {
            "preview_argument": "preview_only",
            "preview_value": True,
            "execute_value": False,
            "ttl_seconds": 900,
        },
        "idempotency": {"argument_name": "idempotency_key", "required_for_execution": True},
        "completion": {
            "evidence": "declared",
            "receipts": ["acme.note.saved"],
            "basis": "confirmed_mutation",
        },
    }


def _manifest_with(capability):  # type: ignore[no-untyped-def]
    return {
        "schema_version": "6.0",
        "id": "acme-notes",
        "name": "Acme Notes",
        "version": "0.1.0",
        "description": "Reads and saves notes in Acme.",
        "author": "Nutria",
        "runtime_types": ["remote_mcp"],
        "capabilities": [
            {
                "id": "acme.resource",
                "title": "Resource",
                "description": "One resource.",
                "domains": ["products"],
                "effect": "read",
                "effect_scope": "world",
                "tool": "get_resource",
                "connection_id": "acme",
                "requirements": {"authority": "read", "audience": ["private_internal"]},
                "exposure": "model",
                "produces": [
                    {
                        "result_path": ".item",
                        "resource_type": "acme.item",
                        "output_name": "item",
                        "data_class": "non_personal",
                    }
                ],
            },
            capability,
        ],
        "world_providers": [
            {
                "id": "acme",
                "title": "Acme",
                "description": "Authoritative Acme resources.",
                "connection_id": "acme",
                "resource_types": [
                    {
                        "id": "acme.item",
                        "title": "Item",
                        "description": "One item.",
                        "identity_fields": ["id"],
                    }
                ],
            }
        ],
    }


def test_type_is_exported_next_to_the_other_enums() -> None:
    assert RecommendedPermission.WITHOUT_ASKING == "without_asking"
    assert RecommendedPermission.WITHOUT_ASKING_WHEN_REQUESTED == "without_asking_when_requested"
    assert RecommendedPermission.ASK == "ask"
    assert "RecommendedPermission" in nutria_plugin.__all__


def test_default_is_none_not_stated() -> None:
    descriptor = CapabilityDescriptor.model_validate(_write_capability())
    assert descriptor.recommended_permission is None


@pytest.mark.parametrize(
    "value", ["without_asking", "without_asking_when_requested", "ask"]
)
def test_write_capability_accepts_each_value(value: str) -> None:
    descriptor = CapabilityDescriptor.model_validate(
        _write_capability(recommended_permission=value)
    )
    assert descriptor.recommended_permission == value
    assert descriptor.recommended_permission == RecommendedPermission(value)


def test_json_dump_includes_the_field_and_round_trips() -> None:
    payload = _write_capability(recommended_permission="without_asking")
    descriptor = CapabilityDescriptor.model_validate(payload)

    dumped = descriptor.model_dump(mode="json")
    assert dumped["recommended_permission"] == "without_asking"

    restored = CapabilityDescriptor.model_validate(json.loads(json.dumps(dumped)))
    assert restored == descriptor
    assert restored.recommended_permission == RecommendedPermission.WITHOUT_ASKING


def test_unstated_field_is_null_in_a_plain_dump_and_absent_when_none_is_excluded() -> None:
    descriptor = CapabilityDescriptor.model_validate(_write_capability())
    assert descriptor.model_dump(mode="json")["recommended_permission"] is None
    assert "recommended_permission" not in descriptor.model_dump(mode="json", exclude_none=True)


@pytest.mark.parametrize("effect", ["read", "external_write"])
@pytest.mark.parametrize(
    "value", ["without_asking", "without_asking_when_requested", "ask"]
)
def test_any_value_is_rejected_outside_write(effect: str, value: str) -> None:
    overrides = _write_capability(recommended_permission=value, effect=effect)
    if effect == "read":
        overrides.update(
            effect_scope="world",
            completion=None,
            produces=[
                {
                    "result_path": ".item",
                    "resource_type": "acme.item",
                    "output_name": "item",
                    "data_class": "non_personal",
                }
            ],
        )
    else:
        overrides.pop("completion")
        overrides.update(effect_scope="world", **_prepared_contracts())
    with pytest.raises(ValidationError) as excinfo:
        CapabilityDescriptor.model_validate(overrides)
    message = str(excinfo.value)
    assert "recommended_permission" in message
    assert "acme.notes.save" in message
    assert "'write'" in message


def test_unknown_value_is_rejected() -> None:
    with pytest.raises(ValidationError, match="recommended_permission"):
        CapabilityDescriptor.model_validate(_write_capability(recommended_permission="never"))


def test_no_safety_field_exists() -> None:
    with pytest.raises(ValidationError, match="safety"):
        CapabilityDescriptor.model_validate(_write_capability(safety="safe"))


@pytest.mark.parametrize(
    "value", ["without_asking", "without_asking_when_requested"]
)
def test_without_asking_values_are_rejected_with_a_prepared_action(value: str) -> None:
    payload = _write_capability(
        recommended_permission=value,
        effect_scope="world",
        **_prepared_contracts(),
    )
    with pytest.raises(ValidationError) as excinfo:
        CapabilityDescriptor.model_validate(payload)
    message = str(excinfo.value)
    assert "acme.notes.save" in message
    assert f"'{value}' with a prepared_action" in message
    assert "prepared_action" in message


def test_ask_is_allowed_with_a_prepared_action() -> None:
    descriptor = CapabilityDescriptor.model_validate(
        _write_capability(
            recommended_permission="ask",
            effect_scope="world",
            **_prepared_contracts(),
        )
    )
    assert descriptor.recommended_permission == "ask"


def test_manifest_without_the_field_loads_and_round_trips() -> None:
    manifest = PluginManifest.model_validate(_manifest_with(_write_capability()))
    assert manifest.capabilities[1].recommended_permission is None

    dumped = manifest.model_dump(mode="json")
    assert dumped["capabilities"][1]["recommended_permission"] is None
    assert PluginManifest.model_validate(dumped) == manifest
    restored_bytes = json.dumps(dumped).encode()
    assert PluginManifest.from_json_bytes(restored_bytes) == manifest


@pytest.mark.parametrize(
    "value", ["without_asking", "without_asking_when_requested", "ask"]
)
def test_manifest_round_trip_keeps_the_recommendation(value: str) -> None:
    manifest = PluginManifest.model_validate(
        _manifest_with(_write_capability(recommended_permission=value))
    )
    dumped = manifest.model_dump(mode="json", exclude_none=True)
    assert dumped["capabilities"][1]["recommended_permission"] == value
    restored = PluginManifest.from_json_bytes(json.dumps(dumped).encode())
    assert restored.capabilities[1].recommended_permission == value


@pytest.mark.parametrize(
    "fixture",
    [
        "manifest_0_9_mrw.json",
        "manifest_0_10_email.json",
        "manifest_0_17_unix_server.json",
    ],
)
def test_older_manifests_without_the_field_load_unchanged(fixture: str) -> None:
    manifest = PluginManifest.from_file(FIXTURES / fixture)
    assert manifest.schema_version == "6.0"
    assert all(c.recommended_permission is None for c in manifest.capabilities)
    plain = manifest.model_dump(mode="json")
    assert all(c["recommended_permission"] is None for c in plain["capabilities"])
    excluded = manifest.model_dump(mode="json", exclude_none=True)
    assert all("recommended_permission" not in c for c in excluded["capabilities"])


def _operator_manifest(recommendation: str, capability_id: str = "unix.files.write") -> dict:
    path = FIXTURES / "manifest_0_17_unix_server.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    for capability in data["capabilities"]:
        if capability["id"] == capability_id:
            capability["recommended_permission"] = recommendation
    return data


@pytest.mark.parametrize(
    "value", ["without_asking", "without_asking_when_requested"]
)
def test_without_asking_values_are_rejected_for_an_operator_role_capability(
    value: str,
) -> None:
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_operator_manifest(value))
    message = str(excinfo.value)
    assert "unix.files.write" in message
    assert f"'{value}' while bound as operator" in message
    assert "operator" in message


def test_ask_is_allowed_for_an_operator_role_capability() -> None:
    manifest = PluginManifest.model_validate(_operator_manifest("ask"))
    capability = next(c for c in manifest.capabilities if c.id == "unix.files.write")
    assert capability.recommended_permission == "ask"


# Every write-effect capability bound by a role of the 0.16 UNIX server profile in the
# fixture (open/write/exec/close/rollback). The read-bound roles are covered by the
# effect rule instead.
_WRITE_ROLE_CAPABILITIES = [
    "unix.session.open",
    "unix.files.write",
    "unix.shell.exec",
    "unix.session.close",
    "unix.session.rollback",
]


@pytest.mark.parametrize("value", ["without_asking", "without_asking_when_requested"])
@pytest.mark.parametrize("capability_id", _WRITE_ROLE_CAPABILITIES)
def test_without_asking_values_are_rejected_for_every_write_role_capability(
    value: str, capability_id: str
) -> None:
    data = _operator_manifest(value, capability_id)
    bound = set(data["operator_profiles"][0]["roles"].values())
    assert capability_id in bound
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(data)
    message = str(excinfo.value)
    assert capability_id in message
    assert f"'{value}' while bound as operator" in message


@pytest.mark.parametrize("capability_id", _WRITE_ROLE_CAPABILITIES)
def test_ask_is_allowed_for_every_write_role_capability(capability_id: str) -> None:
    manifest = PluginManifest.model_validate(_operator_manifest("ask", capability_id))
    capability = next(c for c in manifest.capabilities if c.id == capability_id)
    assert capability.recommended_permission == "ask"


@pytest.mark.parametrize(
    "value", ["without_asking", "without_asking_when_requested"]
)
def test_without_asking_values_are_allowed_when_no_operator_profile_binds_it(
    value: str,
) -> None:
    data = copy.deepcopy(_operator_manifest(value))
    data["operator_profiles"] = []
    manifest = PluginManifest.model_validate(data)
    capability = next(c for c in manifest.capabilities if c.id == "unix.files.write")
    assert capability.recommended_permission == value
