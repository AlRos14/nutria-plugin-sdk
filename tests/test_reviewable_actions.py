"""Contract validation tests for host-owned reviewable actions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from nutria_plugin import PluginManifest, ReviewableActionContract, ReviewableActionField

FIXTURES = Path(__file__).parent / "fixtures"


def _contract(**overrides):
    data = {
        "id": "email-reply",
        "kind": "customer_message",
        "channel": "email",
        "modes": ["reply"],
        "connection_id": "email",
        "prepare_capability": "email.reply.prepare",
        "execute_capability": "email.send.reply",
        "argument_map": {
            "recipient": "recipient",
            "body": "body",
            "subject": "subject",
            "reply_target": "reply_to_message_id",
            "source_ref": "source_email_id",
            "source_fingerprint": "source_fingerprint",
            "idempotency_key": "idempotency_key",
        },
        "required_fields": ["recipient", "body"],
        "editable_fields": ["body", "subject"],
    }
    data.update(overrides)
    return data


def _capabilities():
    return [
        {
            "id": "email.reply.prepare",
            "title": "Prepare email reply",
            "description": "Resolve the source email envelope without writing.",
            "domains": ["email"],
            "effect": "read",
            "effect_scope": "world",
            "tool": "prepare_email_reply",
            "connection_id": "email",
            "produces": [
                {
                    "result_path": ".thread",
                    "resource_type": "email_thread",
                    "output_name": "thread", "data_class": "non_personal",
                }
            ],
            "requirements": {
                "authority": "read",
                "audience": ["private_internal", "team_internal"],
                "task_context": "required",
            },
            "exposure": "model",
        },
        {
            "id": "email.send.reply",
            "title": "Send email reply",
            "description": "Deliver the exact approved email reply.",
            "domains": ["email"],
            "effect": "external_write",
            "effect_scope": "world",
            "tool": "send_resolved_email_reply",
            "connection_id": "email",
            "consumes": [
                {"name": "action", "resource_type": "prepared_action"}
            ],
            "inputs": [
                {
                    "kind": "value",
                    "semantic_field": "recipient",
                    "argument_name": "recipient",
                    "data_class": "personal_identifier",
                    "accepted_origins": ["current_user", "world_resource"],
                },
                {
                    "kind": "value",
                    "semantic_field": "body", "data_class": "non_personal",
                    "argument_name": "body",
                    "accepted_origins": ["current_user"],
                },
                {
                    "kind": "value",
                    "semantic_field": "subject", "data_class": "non_personal",
                    "argument_name": "subject",
                    "required": False,
                    "accepted_origins": ["current_user", "world_resource"],
                },
                {
                    "kind": "value",
                    "semantic_field": "reply_target", "data_class": "non_personal",
                    "argument_name": "reply_to_message_id",
                    "required": False,
                    "accepted_origins": ["world_resource"],
                },
                {
                    "kind": "value",
                    "semantic_field": "source_ref", "data_class": "non_personal",
                    "argument_name": "source_email_id",
                    "required": False,
                    "accepted_origins": ["world_resource"],
                },
                {
                    "kind": "value",
                    "semantic_field": "source_fingerprint", "data_class": "non_personal",
                    "argument_name": "source_fingerprint",
                    "required": False,
                    "accepted_origins": ["world_resource"],
                },
                {
                    "kind": "value",
                    "semantic_field": "idempotency_key", "data_class": "non_personal",
                    "argument_name": "idempotency_key",
                    "accepted_origins": ["current_user"],
                },
            ],
            "requirements": {
                "authority": "write_external",
                "audience": ["private_internal", "team_internal"],
                "task_context": "required",
            },
            "completion": {
                "evidence": "declared",
                "receipts": ["email.sent"],
                "basis": "delivery_confirmation",
            },
            "exposure": "host",
            "non_callable_reason": {
                "code": "approval_required",
                "safe_summary": "The trusted host executes the reviewed reply.",
            },
            "reviewable_action_id": "email-reply",
        },
    ]


def _manifest(**overrides):
    data = {
        "schema_version": "6.0",
        "id": "email-plugin",
        "name": "Email",
        "version": "1.0.0",
        "description": "Email delivery",
        "author": "Nutria",
        "runtime_types": ["remote_mcp"],
        "capabilities": _capabilities(),
        "world_providers": [
            {
                "id": "email",
                "title": "Email",
                "description": "Authoritative mailbox resources.",
                "connection_id": "email",
                "resource_types": [
                    {
                        "id": "email_message",
                        "title": "Email message",
                        "description": "One stable email message.",
                        "identity_fields": ["id"],
                    },
                    {
                        "id": "email_thread",
                        "title": "Email thread",
                        "description": "One stable email thread.",
                        "identity_fields": ["id"],
                    }
                ],
            }
        ],
        "reviewable_actions": [_contract()],
    }
    data.update(overrides)
    return data


def test_contract_has_stable_fingerprint():
    contract = ReviewableActionContract.model_validate(_contract())
    assert contract.execute_capability == "email.send.reply"
    assert contract.prepare_capability == "email.reply.prepare"
    assert contract.fingerprint() == ReviewableActionContract.model_validate(
        _contract()
    ).fingerprint()


def test_schema_1_x_is_rejected():
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(schema_version="1.1"))


def test_schema_version_is_required():
    payload = _manifest(reviewable_actions=[])
    payload.pop("schema_version")
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(payload)


def test_duplicate_contract_ids_rejected():
    with pytest.raises(ValidationError, match="duplicate"):
        PluginManifest.model_validate(_manifest(reviewable_actions=[_contract(), _contract()]))


@pytest.mark.parametrize(
    "override",
    [
        {"modes": ["unknown"]},
        {"editable_fields": ["recipient"]},
        {"argument_map": {"recipient": "to", "body": "to"}},
        {"argument_map": {"body": "body"}},
        {"prepare_capability": "email.send.reply"},
    ],
)
def test_invalid_contracts_rejected(override):
    with pytest.raises(ValidationError):
        ReviewableActionContract.model_validate(_contract(**override))


def test_invalid_connection_and_argument_names_rejected():
    with pytest.raises(ValidationError):
        ReviewableActionContract.model_validate(_contract(connection_id="../email"))
    with pytest.raises(ValidationError):
        ReviewableActionContract.model_validate(
            _contract(argument_map={"recipient": "recipient", "body": "bad key"})
        )


def test_unknown_capability_reference_rejected():
    with pytest.raises(ValidationError, match="unknown execution capability"):
        PluginManifest.model_validate(
            _manifest(reviewable_actions=[_contract(execute_capability="email.send.missing")])
        )


def test_reviewable_external_write_must_be_host_only():
    capabilities = _capabilities()
    capabilities[1]["exposure"] = "model"
    capabilities[1].pop("non_callable_reason")
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(capabilities=capabilities))


def test_preparation_capability_cannot_be_an_external_write():
    capabilities = _capabilities()
    capabilities[0]["effect"] = "external_write"
    capabilities[0]["inputs"] = [
        {
            "kind": "value",
            "semantic_field": "body", "data_class": "non_personal",
            "argument_name": "body",
            "accepted_origins": ["current_user"],
        }
    ]
    capabilities[0].update({
        "prepared_action": {
            "preview_argument": "preview_only",
            "preview_value": True,
            "execute_value": False,
            "ttl_seconds": 3600,
        },
        "idempotency": {
            "argument_name": "idempotency_key",
            "required_for_execution": True,
        },
        "completion": {"evidence": "declared", "receipts": ["email.sent"], "basis": "provider_outcome"},
    })
    with pytest.raises(ValidationError, match="cannot use external_write"):
        PluginManifest.model_validate(_manifest(capabilities=capabilities))


def test_preparation_capability_may_use_its_actual_write_effect():
    capabilities = _capabilities()
    capabilities[0]["effect"] = "write"
    capabilities[0]["effect_scope"] = "lifecycle"
    capabilities[0]["completion"] = {
        "evidence": "declared",
        "receipts": ["prepared_action.stored"],
        "basis": "prepared_action",
    }
    capabilities[0]["inputs"] = [
        {
            "kind": "value",
            "semantic_field": "body", "data_class": "non_personal",
            "argument_name": "body",
            "accepted_origins": ["current_user"],
        }
    ]

    manifest = PluginManifest.model_validate(_manifest(capabilities=capabilities))

    assert manifest.capabilities[0].effect.value == "write"


def _attachment_input(**overrides):
    data = {
        "kind": "resource",
        "semantic_field": "attachments",
        "argument_name": "attachments",
        "resource_type": "artifact",
        "required": False,
        "data_class": "personal_content",
        "accepted_origins": ["world_resource"],
        "many": True,
        "artifact": {
            "media_types": ["application/pdf", "image/*"],
            "max_bytes": 1_024,
            "delivery": "inline_base64",
            "max_items": 5,
            "max_total_bytes": 4_096,
        },
    }
    data.update(overrides)
    return data


def _manifest_with_attachment_input(binding: dict) -> dict:
    capabilities = _capabilities()
    capabilities[1]["inputs"] = [*capabilities[1]["inputs"], binding]
    contract = _contract()
    contract["argument_map"] = {**contract["argument_map"], "attachments": "attachments"}
    return _manifest(capabilities=capabilities, reviewable_actions=[contract])


def test_attachments_map_to_a_many_artifact_input():
    manifest = PluginManifest.model_validate(
        _manifest_with_attachment_input(_attachment_input())
    )

    assert (
        manifest.reviewable_actions[0].argument_map[ReviewableActionField.ATTACHMENTS]
        == "attachments"
    )


@pytest.mark.parametrize(
    "binding",
    [
        _attachment_input(many=False),
        _attachment_input(many=False, artifact=None),
        {
            "kind": "value",
            "semantic_field": "attachments",
            "argument_name": "attachments",
            "required": False,
            "data_class": "non_personal",
            "accepted_origins": ["current_user"],
        },
    ],
)
def test_attachments_require_a_list_valued_artifact_input(binding: dict):
    with pytest.raises(ValidationError, match="many artifact input"):
        PluginManifest.model_validate(_manifest_with_attachment_input(binding))


def test_a_0_10_manifest_fixture_still_validates():
    raw = json.loads(
        (FIXTURES / "manifest_0_10_email.json").read_text(encoding="utf-8")
    )

    manifest = PluginManifest.model_validate(raw)

    delivery = next(item for item in manifest.capabilities if item.id == "email.send.reply")
    attachment = next(item for item in delivery.inputs if item.semantic_field == "attachment")
    assert attachment.many is False
    assert attachment.artifact is not None
    assert attachment.artifact.max_items == 10
    assert attachment.artifact.max_total_bytes is None
    assert ReviewableActionField.ATTACHMENTS.value not in manifest.reviewable_actions[0].argument_map
