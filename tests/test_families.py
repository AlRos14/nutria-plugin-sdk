"""Capability-family data, lookup, implements validation and conformance codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from nutria_plugin import (
    ArtifactSpec,
    CapabilityDescriptor,
    CapabilityEffect,
    DataClass,
    FamilyLookupError,
    PluginManifest,
    check_family_conformance,
    family_roots,
    family_verb,
    load_family,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SHIPPING_VERBS = [
    "shipping.shipment.tracking",
    "shipping.shipment.create",
    "shipping.shipment.cancel",
    "shipping.shipment.label",
    "shipping.shipment.confirm",
]


def _input(name: str, data_class: str) -> dict:
    return {
        "kind": "value",
        "semantic_field": name,
        "argument_name": name,
        "data_class": data_class,
        "accepted_origins": ["current_user", "world_resource"],
    }


def _output(name: str, data_class: str, *, path: str) -> dict:
    return {
        "result_path": path,
        "resource_type": "acme.shipment",
        "output_name": name,
        "data_class": data_class,
    }


def _read_capability(*, tool: str, inputs: list[dict], produces: list[dict], **overrides) -> dict:
    payload = {
        "id": f"acme.shipments.{tool}",
        "title": "Read shipments",
        "description": "Read authoritative shipment data.",
        "domains": ["shipping.acme"],
        "effect": "read",
        "effect_scope": "world",
        "tool": tool,
        "requirements": {
            "authority": "read",
            "audience": ["private_internal", "team_internal"],
            "task_context": "optional",
        },
        "exposure": "model",
        "inputs": inputs,
        "produces": produces,
    }
    payload.update(overrides)
    return payload


def _write_capability(
    *,
    tool: str,
    inputs: list[dict],
    produces: list[dict],
    basis: str,
    **overrides,
) -> dict:
    payload = {
        "id": f"acme.shipments.{tool}",
        "title": "Write shipments",
        "description": "Change one shipment after an exact preview.",
        "domains": ["shipping.acme"],
        "effect": "external_write",
        "effect_scope": "world",
        "tool": tool,
        "requirements": {
            "authority": "write_external",
            "audience": ["private_internal", "team_internal"],
            "task_context": "optional",
        },
        "exposure": "model",
        "prepared_action": {
            "preview_argument": "preview_only",
            "preview_value": True,
            "execute_value": False,
            "ttl_seconds": 900,
        },
        "idempotency": {"argument_name": "idempotency_key", "required_for_execution": True},
        "completion": {
            "evidence": "declared",
            "receipts": ["acme.shipment.changed"],
            "basis": basis,
            "targets": "single",
        },
        "inputs": inputs,
        "produces": produces,
    }
    payload.update(overrides)
    return payload


def _tracking() -> CapabilityDescriptor:
    return CapabilityDescriptor.model_validate(
        _read_capability(
            tool="tracking",
            implements=["shipping.shipment.tracking@1"],
            inputs=[_input("shipment_id", "operational_identifier")],
            produces=[
                _output("shipment_id", "operational_identifier", path=".shipment.shipment_id"),
                _output("status", "non_personal", path=".shipment.status"),
                _output("status_time", "non_personal", path=".shipment.status_time"),
                _output(
                    "tracking_reference",
                    "operational_identifier",
                    path=".shipment.tracking_reference",
                ),
            ],
        )
    )


def _label() -> CapabilityDescriptor:
    return CapabilityDescriptor.model_validate(
        _read_capability(
            tool="label",
            implements=["shipping.shipment.label@1"],
            inputs=[_input("shipment_id", "operational_identifier")],
            produces=[
                {
                    "result_path": ".label",
                    "resource_type": "artifact",
                    "output_name": "label",
                    "data_class": "personal_content",
                    "artifact": {
                        "media_types": ["application/pdf"],
                        "max_bytes": 10_000_000,
                        "delivery": "inline_base64",
                    },
                }
            ],
        )
    )


def _create() -> CapabilityDescriptor:
    return CapabilityDescriptor.model_validate(
        _write_capability(
            tool="create",
            implements=["shipping.shipment.create@1"],
            basis="confirmed_mutation",
            inputs=[
                _input("recipient_name", "personal_identifier"),
                _input("recipient_phone", "personal_identifier"),
                _input("recipient_address_line", "personal_identifier"),
                _input("recipient_postcode", "non_personal"),
                _input("recipient_city", "personal_identifier"),
                _input("package_count", "non_personal"),
                _input("weight_kg", "non_personal"),
            ],
            produces=[
                _output("shipment_id", "operational_identifier", path=".shipment.shipment_id"),
                _output("status", "non_personal", path=".shipment.status"),
            ],
        )
    )


def _cancel() -> CapabilityDescriptor:
    return CapabilityDescriptor.model_validate(
        _write_capability(
            tool="cancel",
            implements=["shipping.shipment.cancel@1"],
            basis="confirmed_mutation",
            inputs=[_input("shipment_id", "operational_identifier")],
            produces=[
                _output("shipment_id", "operational_identifier", path=".shipment.shipment_id"),
                _output("status", "non_personal", path=".shipment.status"),
            ],
        )
    )


def _confirm() -> CapabilityDescriptor:
    return CapabilityDescriptor.model_validate(
        _write_capability(
            tool="confirm",
            implements=["shipping.shipment.confirm@1"],
            basis="verified_readback",
            inputs=[_input("shipment_id", "operational_identifier")],
            produces=[
                _output("shipment_id", "operational_identifier", path=".shipment.shipment_id"),
                _output("status", "non_personal", path=".shipment.status"),
            ],
        )
    )


def test_shipping_family_data_loads_and_is_packaged():
    assert "shipping" in family_roots()

    family = load_family("shipping", 1)

    assert family.family == "shipping"
    assert family.major == 1
    assert [verb.id for verb in family.verbs] == SHIPPING_VERBS


def test_shipping_tracking_is_the_minimum_consumer_fact():
    tracking = family_verb("shipping.shipment.tracking@1")
    status = next(field for field in tracking.outputs if field.name == "status")

    assert tracking.effect == CapabilityEffect.READ
    assert {"delivered", "incident"} <= set(status.values)
    assert {field.name for field in tracking.outputs} == {
        "shipment_id",
        "status",
        "status_time",
        "tracking_reference",
    }


def test_shipping_label_is_a_pdf_artifact_and_confirm_is_optional():
    label = family_verb("shipping.shipment.label@1")
    confirm = family_verb("shipping.shipment.confirm@1")

    assert label.outputs[0].name == "label"
    assert label.outputs[0].artifact_media_types == ["application/pdf"]
    assert confirm.optional is True
    assert confirm.completion_basis == "verified_readback"


@pytest.mark.parametrize(
    "builder",
    [_tracking, _create, _cancel, _label, _confirm],
    ids=["tracking", "create", "cancel", "label", "confirm"],
)
def test_every_shipping_verb_has_a_conforming_capability(builder):
    capability = builder()

    assert capability.implements
    assert check_family_conformance(capability) == []


def test_family_verb_lookup_reports_unknown_verb_major_and_shape():
    with pytest.raises(FamilyLookupError, match="no verb"):
        family_verb("shipping.shipment.missing@1")
    with pytest.raises(FamilyLookupError, match="major 1, not 2"):
        family_verb("shipping.shipment.create@2")
    with pytest.raises(FamilyLookupError, match="invalid family verb reference"):
        family_verb("shipping/shipment/create@1")
    with pytest.raises(FamilyLookupError, match="unknown capability family"):
        load_family("unknown", 1)


def test_unknown_verb_is_a_stable_violation():
    capability = _tracking().model_copy(
        update={"implements": ["shipping.shipment.missing@1"]}
    )

    assert check_family_conformance(capability) == [
        "unknown_family_verb:shipping.shipment.missing"
    ]


def test_wrong_major_is_a_stable_violation():
    capability = _create().model_copy(
        update={"implements": ["shipping.shipment.create@2"]}
    )

    assert check_family_conformance(capability) == [
        "unknown_family_major:shipping.shipment.create@2"
    ]


def test_missing_required_input_and_output_are_named():
    capability = _tracking().model_copy(update={"inputs": [], "produces": []})

    violations = check_family_conformance(capability)

    assert "missing_family_input:shipment_id" in violations
    assert "missing_family_output:status_time" in violations


def test_incompatible_family_field_data_class_is_rejected():
    capability = _tracking()
    changed = capability.inputs[0].model_copy(
        update={"data_class": DataClass.NON_PERSONAL}
    )
    capability = capability.model_copy(update={"inputs": [changed]})

    assert check_family_conformance(capability) == [
        "incompatible_family_input_data_class:shipment_id"
    ]


def test_domain_outside_the_family_root_is_rejected():
    capability = _create().model_copy(update={"domains": ["orders"]})

    assert check_family_conformance(capability) == [
        "family_domain_outside_root:shipping.shipment.create@1"
    ]


def test_effect_mismatch_is_rejected():
    capability = _tracking().model_copy(
        update={"effect": CapabilityEffect.EXTERNAL_WRITE}
    )

    assert check_family_conformance(capability) == [
        "family_effect_mismatch:shipping.shipment.tracking@1"
    ]


def test_completion_basis_mismatch_is_rejected():
    capability = _create()
    completion = capability.completion.model_copy(update={"basis": "provider_outcome"})
    capability = capability.model_copy(update={"completion": completion})

    assert check_family_conformance(capability) == [
        "family_completion_basis_mismatch:shipping.shipment.create@1"
    ]


def test_label_output_must_accept_the_family_media_type():
    capability = _label()
    output = capability.produces[0].model_copy(
        update={
            "artifact": ArtifactSpec(
                media_types=["image/png"],
                max_bytes=10_000_000,
                delivery="inline_base64",
            )
        }
    )
    capability = capability.model_copy(update={"produces": [output]})

    assert check_family_conformance(capability) == [
        "family_output_media_type_not_accepted:label:application/pdf"
    ]


def test_label_output_must_be_an_artifact_with_a_spec():
    capability = _label()
    missing_spec = capability.produces[0].model_copy(update={"artifact": None})
    not_artifact = capability.produces[0].model_copy(
        update={"resource_type": "acme.label", "artifact": None}
    )

    assert check_family_conformance(
        capability.model_copy(update={"produces": [missing_spec]})
    ) == ["family_output_artifact_spec_missing:label"]
    assert check_family_conformance(
        capability.model_copy(update={"produces": [not_artifact]})
    ) == ["family_output_not_artifact:label"]


def test_capability_family_validation_names_the_missing_field():
    payload = _tracking().model_dump(mode="json")
    payload["produces"] = payload["produces"][:-1]

    with pytest.raises(ValidationError, match="missing_family_output:tracking_reference"):
        CapabilityDescriptor.model_validate(payload)


def test_implements_rejects_malformed_and_repeated_references():
    payload = _tracking().model_dump(mode="json")
    payload["implements"] = ["shipping.shipment.tracking"]
    with pytest.raises(ValidationError, match="implements"):
        CapabilityDescriptor.model_validate(payload)

    payload["implements"] = [
        "shipping.shipment.tracking@1",
        "shipping.shipment.tracking@1",
    ]
    with pytest.raises(ValidationError, match="repeat"):
        CapabilityDescriptor.model_validate(payload)


def test_zero_nine_manifest_with_mrw_domain_still_validates():
    raw = json.loads((FIXTURES / "manifest_0_9_mrw.json").read_text(encoding="utf-8"))

    with pytest.warns(DeprecationWarning):
        manifest = PluginManifest.model_validate(raw)

    assert manifest.schema_version == "6.0"
    assert manifest.capabilities[0].domains == ["mrw"]
    assert manifest.capabilities[0].implements == []


def test_shipping_family_data_is_declarative_and_source_traceable():
    family = load_family("shipping", 1)

    for verb in family.verbs:
        field_names = {field.name for field in verb.inputs + verb.outputs}
        source_fields = {source.field for source in verb.sources}
        assert field_names == source_fields
        assert verb.sources
        assert verb.conformance_vectors
        assert verb.id.count(".") == 2


def test_family_contract_vocabulary_has_no_provider_names():
    family = load_family("shipping", 1)
    vocabulary: list[str] = []
    for verb in family.verbs:
        vocabulary.extend([verb.id, verb.description])
        for field in verb.inputs + verb.outputs:
            vocabulary.extend(
                [
                    field.name,
                    field.unit,
                    field.meaning,
                    *field.values,
                    *field.artifact_media_types,
                ]
            )
        for vector in verb.conformance_vectors:
            vocabulary.extend([vector.id, vector.description])
    text = " ".join(vocabulary).lower()

    for provider_name in ("mrw", "correos", "whatsapp", "email", "trello"):
        assert provider_name not in text
