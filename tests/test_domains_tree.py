"""The domain tree, its provider subdomains and the 0.9 aliases."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from nutria_plugin import (
    BUSINESS_DOMAIN_ROOTS,
    CAPABILITY_DOMAIN_IDS,
    DEPRECATED_DOMAIN_ALIASES,
    DOMAIN_LABELS,
    CapabilityDescriptor,
    CapabilityDomain,
    ResourceType,
    canonical_domain,
    domain_root,
    is_valid_domain,
    normalize_domains,
)

CLOSED_ROOTS = {
    "products",
    "orders",
    "shipping",
    "messaging",
    "tasks",
    "content",
    "erp",
    "external",
}

LEGACY_ALIASES = {
    "mrw": "shipping.mrw",
    "whatsapp": "messaging.whatsapp",
    "email": "messaging.email",
    "trello": "tasks.trello",
}


def _read_capability(**overrides):
    payload = {
        "id": "acme.shipments.read",
        "title": "Read one shipment",
        "description": "Read one shipment from the legacy domain.",
        "domains": ["mrw"],
        "effect": "read",
        "effect_scope": "world",
        "tool": "read_shipment",
        "requirements": {
            "authority": "read",
            "audience": ["private_internal", "team_internal"],
            "task_context": "optional",
        },
        "exposure": "model",
        "inputs": [
            {
                "kind": "value",
                "semantic_field": "shipment_id",
                "argument_name": "shipment_id",
                "data_class": "operational_identifier",
                "accepted_origins": ["current_user"],
            }
        ],
        "produces": [
            {
                "result_path": ".shipment",
                "resource_type": "acme.shipment",
                "output_name": "shipment",
                "data_class": "personal_identifier",
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_closed_business_roots_are_the_tree_roots():
    assert BUSINESS_DOMAIN_ROOTS == CLOSED_ROOTS
    assert CLOSED_ROOTS <= CAPABILITY_DOMAIN_IDS
    assert {domain.value for domain in CapabilityDomain} >= CLOSED_ROOTS
    for root in CLOSED_ROOTS:
        assert is_valid_domain(root)
        assert DOMAIN_LABELS[root]


def test_new_roots_have_spanish_labels():
    assert DOMAIN_LABELS[CapabilityDomain.SHIPPING] == "Envíos"
    assert DOMAIN_LABELS[CapabilityDomain.MESSAGING] == "Mensajería"
    assert DOMAIN_LABELS[CapabilityDomain.CONTENT] == "Contenidos"
    assert DOMAIN_LABELS[CapabilityDomain.ERP] == "ERP"


@pytest.mark.parametrize(
    "domain_id",
    [
        "shipping.acme",
        "shipping.a1",
        "messaging.desk",
        "tasks.board",
        "external.client",
        "products.catalog",
    ],
)
def test_provider_subdomains_are_valid(domain_id):
    assert is_valid_domain(domain_id)
    assert canonical_domain(domain_id) == domain_id
    assert domain_root(domain_id) == domain_id.split(".", 1)[0]


@pytest.mark.parametrize(
    "domain_id",
    [
        "shipping.",
        "shipping.MRW",
        "shipping.a",
        "shipping." + "a" * 42,
        "shipping.mrw.extra",
        "unknown.acme",
        "Shipping.acme",
        ".shipping",
        "",
    ],
)
def test_unknown_roots_and_malformed_subdomains_are_rejected(domain_id):
    assert not is_valid_domain(domain_id)
    with pytest.raises(ValueError):
        normalize_domains([domain_id])


def test_unknown_root_is_rejected_by_the_helpers():
    with pytest.raises(ValueError, match="unknown capability domain"):
        canonical_domain("unknown.acme")
    with pytest.raises(ValueError, match="unknown capability domain"):
        domain_root("unknown")


@pytest.mark.parametrize("alias, canonical", LEGACY_ALIASES.items())
def test_legacy_aliases_validate_without_being_rewritten(alias, canonical):
    with pytest.warns(DeprecationWarning):
        normalized = normalize_domains([alias])

    assert normalized == (alias,)
    assert alias in CAPABILITY_DOMAIN_IDS
    assert canonical_domain(alias) == canonical
    assert domain_root(alias) == canonical.split(".", 1)[0]
    assert is_valid_domain(alias)


def test_deprecated_alias_table_matches_the_documented_contract():
    assert DEPRECATED_DOMAIN_ALIASES == LEGACY_ALIASES


def test_canonical_domain_leaves_tree_ids_unchanged():
    for domain_id in (*sorted(CLOSED_ROOTS), "shipping.acme"):
        assert canonical_domain(domain_id) == domain_id
    assert domain_root("shipping") == "shipping"


def test_capability_keeps_the_declared_alias_value():
    with pytest.warns(DeprecationWarning):
        capability = CapabilityDescriptor.model_validate(_read_capability(domains=["mrw"]))

    assert capability.domains == ["mrw"]
    with pytest.warns(DeprecationWarning):
        assert normalize_domains(capability.domains) == ("mrw",)


def test_capability_accepts_a_provider_subdomain():
    capability = CapabilityDescriptor.model_validate(_read_capability(domains=["shipping.acme"]))

    assert capability.domains == ["shipping.acme"]


def test_a_bare_family_root_needs_the_family_verb():
    with pytest.raises(ValidationError, match="family root"):
        CapabilityDescriptor.model_validate(_read_capability(domains=["shipping"]))

    capability = CapabilityDescriptor.model_validate(
        _read_capability(
            domains=["shipping"],
            implements=["shipping.shipment.tracking@1"],
            produces=[
                {
                    "result_path": ".shipment.shipment_id",
                    "resource_type": "acme.shipment",
                    "output_name": "shipment_id",
                    "data_class": "operational_identifier",
                },
                {
                    "result_path": ".shipment.status",
                    "resource_type": "acme.shipment",
                    "output_name": "status",
                    "data_class": "non_personal",
                },
                {
                    "result_path": ".shipment.status_time",
                    "resource_type": "acme.shipment",
                    "output_name": "status_time",
                    "data_class": "non_personal",
                },
                {
                    "result_path": ".shipment.tracking_reference",
                    "resource_type": "acme.shipment",
                    "output_name": "tracking_reference",
                    "data_class": "operational_identifier",
                },
            ],
        )
    )

    assert capability.implements == ["shipping.shipment.tracking@1"]


def test_provider_named_resource_types_stay_accepted():
    assert ResourceType.EMAIL_MESSAGE.value == "email_message"
    assert ResourceType.WHATSAPP_CHAT.value == "whatsapp_chat"
    assert ResourceType.TRELLO_CARD.value == "trello_card"
    assert ResourceType.MRW_SHIPMENT.value == "mrw_shipment"
