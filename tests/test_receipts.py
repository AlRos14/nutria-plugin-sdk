"""A host-controlled preview must return the receipt fields its schema binds."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from nutria_plugin import (
    HOST_CONTROL_RECEIPT_FIELDS,
    RECEIPT_CONFORMANCE_VECTORS,
    PluginReceipt,
    ReceiptBindingError,
    assert_host_preserves_receipt,
    assert_receipt_bindings,
    assert_server_receipt_bindings,
    check_receipt_bindings,
    host_controlled_tools,
    receipt_field_for_control,
    required_receipt_fields,
)

_SCHEMA = {
    "properties": {
        "preview_only": {"type": "boolean"},
        "expected_state": {
            "type": "string",
            "x-nutria-host-control": "prepared_action.state_fingerprint",
        },
        "expected_effect": {
            "type": "string",
            "x-nutria-host-control": "prepared_action.normalized_effect_fingerprint",
        },
    }
}


def _preview(receipt=None, **extra):
    payload = {"preview_only": True, **extra}
    if receipt is not None:
        payload["receipt"] = receipt
    return payload


def test_receipt_vectors_match_the_reference_rule() -> None:
    for vector in RECEIPT_CONFORMANCE_VECTORS:
        assert check_receipt_bindings(vector["schema"], vector["snapshot"]) == vector["violations"]


def test_the_control_vocabulary_maps_to_the_receipt_fields() -> None:
    assert HOST_CONTROL_RECEIPT_FIELDS == {
        "prepared_action.state_fingerprint": "state_fingerprint",
        "prepared_action.normalized_effect_fingerprint": "normalized_effect_fingerprint",
    }
    assert receipt_field_for_control("prepared_action.state_fingerprint") == "state_fingerprint"
    assert receipt_field_for_control("prepared_action.unknown") is None
    assert receipt_field_for_control(None) is None


def test_required_receipt_fields_read_markers_and_projected_metadata() -> None:
    assert required_receipt_fields(_SCHEMA) == [
        "state_fingerprint",
        "normalized_effect_fingerprint",
    ]
    assert required_receipt_fields(
        {
            "metadata": {
                "host_control_bindings": {
                    "expected_state": "prepared_action.state_fingerprint",
                    "ignored": "prepared_action.not_projected",
                }
            }
        }
    ) == ["state_fingerprint"]
    assert required_receipt_fields({"properties": {"plain": {"type": "string"}}}) == []


def test_a_complete_receipt_passes_and_missing_or_empty_fields_are_named() -> None:
    assert_receipt_bindings(
        _SCHEMA,
        _preview(
            {
                "state_fingerprint": "state-abc",
                "normalized_effect_fingerprint": "effect-xyz",
            }
        ),
    )

    with pytest.raises(ReceiptBindingError) as absent:
        assert_receipt_bindings(_SCHEMA, _preview())
    assert absent.value.missing_fields == ("state_fingerprint", "normalized_effect_fingerprint")
    assert "state_fingerprint" in str(absent.value)
    assert "normalized_effect_fingerprint" in str(absent.value)

    with pytest.raises(ReceiptBindingError) as blank:
        assert_receipt_bindings(
            _SCHEMA,
            _preview({"state_fingerprint": "", "normalized_effect_fingerprint": "  "}),
        )
    assert blank.value.empty_fields == ("state_fingerprint", "normalized_effect_fingerprint")


def test_plugin_receipt_keeps_host_added_fields_and_rejects_blank_fingerprints() -> None:
    receipt = PluginReceipt.model_validate(
        {
            "state_fingerprint": "state-abc",
            "policy_set_fingerprint": "policy-1",
            "review_state": "incomplete",
        }
    )

    assert receipt.state_fingerprint == "state-abc"
    assert receipt.model_extra == {
        "policy_set_fingerprint": "policy-1",
        "review_state": "incomplete",
    }
    with pytest.raises(ValidationError, match="must not be blank"):
        PluginReceipt.model_validate({"state_fingerprint": " "})


def test_server_helper_checks_only_tools_with_host_controls() -> None:
    tools = [
        SimpleNamespace(name="create", parameters=_SCHEMA),
        SimpleNamespace(name="search", parameters={"properties": {"q": {"type": "string"}}}),
        {"name": "confirm", "inputSchema": _SCHEMA},
    ]
    previews = {
        "create": _preview({"state_fingerprint": "s", "normalized_effect_fingerprint": "e"}),
        "confirm": _preview({"state_fingerprint": "s", "normalized_effect_fingerprint": "e"}),
    }

    assert [name for name, _ in host_controlled_tools(tools)] == ["create", "confirm"]
    assert assert_server_receipt_bindings(tools, previews) == 2

    with pytest.raises(
        ReceiptBindingError, match=r"tool 'confirm'.*no preview result was supplied"
    ):
        assert_server_receipt_bindings(tools, {"create": previews["create"]})

    with pytest.raises(ReceiptBindingError, match="tool 'create'"):
        assert_server_receipt_bindings(tools, {**previews, "create": _preview()})


@pytest.mark.parametrize(
    "host_result",
    [
        SimpleNamespace(receipt={"state_fingerprint": "s", "normalized_effect_fingerprint": "e"}),
        {"receipt": {"state_fingerprint": "s", "normalized_effect_fingerprint": "e"}},
        {"data": {"receipt": {"state_fingerprint": "s", "normalized_effect_fingerprint": "e"}}},
    ],
)
def test_a_host_adapter_must_preserve_every_bound_receipt_field(host_result) -> None:
    provider = _preview({"state_fingerprint": "s", "normalized_effect_fingerprint": "e"})

    assert_host_preserves_receipt(host_result, provider, input_schema=_SCHEMA)


def test_a_host_adapter_that_drops_or_changes_the_receipt_fails() -> None:
    provider = _preview({"state_fingerprint": "s", "normalized_effect_fingerprint": "e"})

    with pytest.raises(ReceiptBindingError) as dropped:
        assert_host_preserves_receipt(SimpleNamespace(receipt=None), provider, input_schema=_SCHEMA)
    assert dropped.value.missing_fields == ("state_fingerprint", "normalized_effect_fingerprint")

    with pytest.raises(ReceiptBindingError) as changed:
        assert_host_preserves_receipt(
            {"receipt": {"state_fingerprint": "s", "normalized_effect_fingerprint": "other"}},
            provider,
            input_schema=_SCHEMA,
        )
    assert changed.value.altered_fields == ("normalized_effect_fingerprint",)


def test_host_helper_needs_a_provider_payload_or_a_schema() -> None:
    with pytest.raises(ValueError, match="needs a provider payload or an input schema"):
        assert_host_preserves_receipt({"receipt": {}})

    with pytest.raises(ReceiptBindingError, match="no receipt to preserve"):
        assert_host_preserves_receipt({"receipt": {}}, _preview())
