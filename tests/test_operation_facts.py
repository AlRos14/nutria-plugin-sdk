"""Provider usage stays observational and is validated as part of operation facts."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from nutria_plugin import (
    OperationFacts,
    ProviderUsageFact,
    provider_usage,
    validate_capability_result,
)

BASE_FACT = {
    "provider": "aws",
    "sku": "video_render",
    "units": Decimal("2.5"),
    "unit": "second",
    "native_currency": "USD",
    "native_amount": Decimal("0.04"),
    "cost_basis": "reported",
    "credential": "AWS_ACCESS_KEY_ID",
    "metadata": {"region": "eu-west-1", "cached": False},
}


def make_fact(**overrides) -> ProviderUsageFact:
    return ProviderUsageFact(**(BASE_FACT | overrides))


def test_provider_usage_fact_accepts_float_amounts_and_scalar_metadata():
    fact = make_fact(
        units=1.5,
        native_amount=0.25,
        metadata={
            "count": 2,
            "cost": 0.25,
            "quality": "medium",
            "discounted": False,
            "note": None,
        },
    )

    assert fact.units == Decimal("1.5")
    assert fact.native_amount == Decimal("0.25")
    assert fact.metadata == {
        "count": 2,
        "cost": 0.25,
        "quality": "medium",
        "discounted": False,
        "note": None,
    }
    assert fact.model_config["extra"] == "forbid"


def test_provider_usage_helper_builds_a_valid_fact():
    fact = provider_usage(
        provider="openai",
        sku="gpt-image-2.6-sunburst:medium",
        units=1,
        unit="image",
        native_currency="USD",
        native_amount=0.08,
        cost_basis="estimated",
        credential="OPENAI_API_KEY",
        metadata={"quality": "medium"},
    )

    assert fact.provider == "openai"
    assert fact.sku == "gpt-image-2.6-sunburst:medium"
    assert fact.native_amount == Decimal("0.08")


@pytest.mark.parametrize(
    ("cost_basis", "native_amount"),
    [
        ("reported", Decimal("0")),
        ("estimated", Decimal("0.01")),
        ("unavailable", None),
    ],
)
def test_cost_basis_amount_combinations(cost_basis, native_amount):
    fact = make_fact(cost_basis=cost_basis, native_amount=native_amount)

    assert fact.native_amount == native_amount


def test_unavailable_cost_can_omit_native_amount():
    payload = {key: value for key, value in BASE_FACT.items() if key != "native_amount"}

    assert ProviderUsageFact(**(payload | {"cost_basis": "unavailable"})).native_amount is None


def test_reported_cost_cannot_omit_native_amount():
    payload = {key: value for key, value in BASE_FACT.items() if key != "native_amount"}

    with pytest.raises(ValidationError, match="native_amount is required"):
        ProviderUsageFact(**payload)


@pytest.mark.parametrize(
    ("cost_basis", "native_amount"),
    [
        ("reported", None),
        ("estimated", None),
        ("unavailable", Decimal("0")),
        ("reported", Decimal("-0.01")),
        ("estimated", Decimal("NaN")),
    ],
)
def test_invalid_cost_basis_amount_combinations_are_rejected(cost_basis, native_amount):
    with pytest.raises(ValidationError):
        make_fact(cost_basis=cost_basis, native_amount=native_amount)


@pytest.mark.parametrize(
    "overrides",
    [
        {"provider": "A"},
        {"provider": "AWS"},
        {"provider": "a" * 51},
        {"sku": ""},
        {"sku": "s" * 101},
        {"units": 0},
        {"units": Decimal("-1")},
        {"units": Decimal("Infinity")},
        {"unit": "s" * 31},
        {"native_currency": "usd"},
        {"native_currency": "US"},
        {"credential": "aws_key"},
        {"credential": "A" * 65},
        {"metadata": {"Region": "eu-west-1"}},
        {"metadata": {"bad-key": "value"}},
        {"metadata": {"k" * 41: "value"}},
        {"metadata": {"nested": ["not a scalar"]}},
        {"extra_field": "forbidden"},
    ],
)
def test_invalid_provider_usage_fields_are_rejected(overrides):
    with pytest.raises(ValidationError):
        make_fact(**overrides)


def test_metadata_and_operation_usage_limits_are_enforced():
    too_many_metadata = {f"key_{index}": index for index in range(21)}
    with pytest.raises(ValidationError):
        make_fact(metadata=too_many_metadata)

    usage = [make_fact() for _ in range(20)]
    assert len(OperationFacts(provider_outcome="succeeded", provider_usage=usage).provider_usage) == 20
    with pytest.raises(ValidationError):
        OperationFacts(provider_outcome="succeeded", provider_usage=[*usage, make_fact()])


@pytest.mark.parametrize(
    "capability",
    [
        {"effect": "read"},
        {"effect": "write", "completion": {"evidence": "none"}},
    ],
    ids=["read", "write"],
)
def test_provider_usage_passes_mcp_result_validation_for_reads_and_writes(capability):
    payload = {
        "operation_facts": {
            "provider_outcome": "succeeded",
            "provider_usage": [
                {
                    "provider": "aws",
                    "sku": "video_render",
                    "units": 2.5,
                    "unit": "second",
                    "native_currency": "USD",
                    "native_amount": 0.04,
                    "cost_basis": "reported",
                    "credential": "AWS_ACCESS_KEY_ID",
                }
            ],
        }
    }

    assert validate_capability_result(capability, structured_content=payload) == payload


def test_existing_operation_facts_default_provider_usage_to_empty():
    assert OperationFacts(provider_outcome="succeeded").provider_usage == []
