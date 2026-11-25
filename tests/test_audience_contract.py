"""The SDK enforces the Host's audience vocabulary and outside-audience matrix."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from nutria_plugin import AUDIENCE_VOCABULARY, CapabilityDescriptor


def _read(*, audience=("private_internal", "public_customer"), inputs=None, data_class="non_personal"):
    return {
        "id": "chat.recent",
        "title": "Recent messages",
        "description": "Recent messages of one chat.",
        "domains": ["whatsapp"],
        "effect": "read",
        "effect_scope": "world",
        "tool": "recent",
        "requirements": {"authority": "read", "audience": list(audience)},
        "exposure": "model",
        "produces": [
            {
                "result_path": ".messages",
                "resource_type": "whatsapp_message",
                "output_name": "messages",
                "many": True,
                "data_class": data_class,
            }
        ],
        "inputs": inputs or [],
    }


_SCOPED_CHAT = {
    "kind": "value",
    "semantic_field": "chat",
    "argument_name": "chat",
    "required": False,
    "data_class": "personal_identifier",
    "accepted_origins": ["current_user"],
    "scope": "conversation_contact",
}


def test_the_audience_vocabulary_is_closed() -> None:
    assert AUDIENCE_VOCABULARY == {"public_customer", "private_internal", "team_internal"}

    for audience in sorted(AUDIENCE_VOCABULARY):
        assert CapabilityDescriptor.model_validate(
            _read(audience=(audience,))
        ).requirements.audience == [audience]

    with pytest.raises(ValidationError, match="unknown: everyone"):
        CapabilityDescriptor.model_validate(_read(audience=("everyone",)))


def test_a_conversation_scope_requires_the_outside_audience() -> None:
    with pytest.raises(ValidationError, match="requires the public_customer audience"):
        CapabilityDescriptor.model_validate(
            _read(audience=("private_internal",), inputs=[_SCOPED_CHAT])
        )


def test_personal_identifier_is_a_private_output_for_the_outside_audience() -> None:
    with pytest.raises(ValidationError, match="personal or identifying content"):
        CapabilityDescriptor.model_validate(_read(data_class="personal_identifier"))

    descriptor = CapabilityDescriptor.model_validate(
        _read(data_class="personal_identifier", inputs=[_SCOPED_CHAT])
    )
    assert descriptor.inputs[0].scope == "conversation_contact"
