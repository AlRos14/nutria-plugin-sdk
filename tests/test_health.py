"""Connection health: the manifest declaration and the shared wire object."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from nutria_plugin import (
    CONNECTION_HEALTH_MALFORMED,
    DEFAULT_HEALTH_INTERVAL_SECONDS,
    MAX_HEALTH_FACTS,
    MAX_HEALTH_INTERVAL_SECONDS,
    MAX_HEALTH_TEXT_LENGTH,
    MIN_HEALTH_INTERVAL_SECONDS,
    ConnectionHealth,
    ConnectionHealthError,
    HealthSpec,
    PluginManifest,
    connection_health,
    parse_connection_health,
)

FIXTURE = Path(__file__).parent / "fixtures" / "manifest_0_9_mrw.json"
CAPABILITY_TOOL = "read_shipment"


def _manifest_payload(**overrides) -> dict:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload.update(overrides)
    return payload


def _health_payload(**overrides) -> dict:
    payload = {
        "state": "ok",
        "checked_at": "2026-11-29T10:00:00+00:00",
        "detail": "The connection answers.",
        "human_action": None,
        "facts": {"account": "sales@example.test", "latency_ms": 42},
    }
    payload.update(overrides)
    return payload


def test_health_spec_defaults_to_a_fifteen_minute_interval():
    spec = HealthSpec(tool=CAPABILITY_TOOL)

    assert spec.interval_seconds == DEFAULT_HEALTH_INTERVAL_SECONDS == 900


@pytest.mark.parametrize(
    "interval",
    [MIN_HEALTH_INTERVAL_SECONDS, 900, MAX_HEALTH_INTERVAL_SECONDS],
)
def test_health_spec_accepts_intervals_within_bounds(interval: int):
    assert HealthSpec(tool=CAPABILITY_TOOL, interval_seconds=interval).interval_seconds == interval


@pytest.mark.parametrize(
    "interval",
    [MIN_HEALTH_INTERVAL_SECONDS - 1, 0, -60, MAX_HEALTH_INTERVAL_SECONDS + 1],
)
def test_health_spec_rejects_intervals_outside_bounds(interval: int):
    with pytest.raises(ValidationError, match="interval_seconds"):
        HealthSpec(tool=CAPABILITY_TOOL, interval_seconds=interval)


@pytest.mark.parametrize("tool", ["check_health", "Check-Health", "health2"])
def test_health_spec_accepts_capability_tool_names(tool: str):
    assert HealthSpec(tool=tool).tool == tool


@pytest.mark.parametrize("tool", ["", "1check", "check health", "check.health", "check/health"])
def test_health_spec_rejects_non_capability_tool_names(tool: str):
    with pytest.raises(ValidationError, match="tool"):
        HealthSpec(tool=tool)


def test_health_spec_tool_name_uses_the_capability_length_limit():
    assert HealthSpec(tool="a" * 128).tool == "a" * 128

    with pytest.raises(ValidationError, match="tool"):
        HealthSpec(tool="a" * 129)


def test_health_spec_rejects_extra_fields():
    with pytest.raises(ValidationError, match="Extra inputs"):
        HealthSpec.model_validate({"tool": CAPABILITY_TOOL, "timeout_seconds": 5})


def test_manifest_without_health_keeps_todays_behaviour():
    manifest = PluginManifest.model_validate(_manifest_payload())

    assert manifest.health is None


def test_manifest_health_tool_must_be_a_declared_capability_tool():
    manifest = PluginManifest.model_validate(
        _manifest_payload(health={"tool": CAPABILITY_TOOL, "interval_seconds": 600})
    )

    assert manifest.health is not None
    assert manifest.health.tool == CAPABILITY_TOOL
    assert manifest.health.interval_seconds == 600


def test_manifest_rejects_a_health_tool_without_a_capability():
    with pytest.raises(ValidationError, match="health.tool.*declared capability tool"):
        PluginManifest.model_validate(_manifest_payload(health={"tool": "not_declared"}))


def test_manifest_rejects_a_health_tool_that_is_not_a_read():
    payload = _manifest_payload()
    read = payload["capabilities"][0]
    write = {
        **read,
        "id": read["id"] + "_touch",
        "tool": "touch_shipment",
        "effect": "write",
        "effect_scope": "internal_state",
        "requirements": {**read["requirements"], "authority": "write_internal"},
        "completion": {"evidence": "none"},
    }
    payload["capabilities"] = [read, write]
    PluginManifest.model_validate(payload)
    payload["health"] = {"tool": "touch_shipment"}

    with pytest.raises(ValidationError, match="must be a read capability"):
        PluginManifest.model_validate(payload)


def test_manifest_accepts_accounts_and_health_together():
    manifest = PluginManifest.model_validate(
        _manifest_payload(
            accounts={"mode": "multiple"},
            health={"tool": CAPABILITY_TOOL},
        )
    )

    assert manifest.accounts is not None
    assert manifest.accounts.mode == "multiple"
    assert manifest.health is not None
    assert manifest.health.tool == CAPABILITY_TOOL


@pytest.mark.parametrize(
    "state",
    ["ok", "degraded", "reauthentication_required", "unreachable", "misconfigured"],
)
def test_connection_health_accepts_every_state(state: str):
    health = ConnectionHealth.model_validate(_health_payload(state=state))

    assert health.state == state


def test_connection_health_parses_an_iso_string_and_normalises_to_utc():
    health = ConnectionHealth.model_validate(
        _health_payload(checked_at="2026-11-29T10:00:00+02:00")
    )

    assert health.checked_at == datetime(2026, 11, 29, 8, 0, tzinfo=UTC)
    assert health.checked_at.tzinfo is UTC


def test_connection_health_rejects_a_naive_checked_at():
    with pytest.raises(ValidationError, match="timezone-aware"):
        ConnectionHealth.model_validate(_health_payload(checked_at="2026-11-29T10:00:00"))


def test_connection_health_rejects_an_unknown_state():
    with pytest.raises(ValidationError, match="state"):
        ConnectionHealth.model_validate(_health_payload(state="offline"))


def test_connection_health_rejects_extra_fields():
    with pytest.raises(ValidationError, match="Extra inputs"):
        ConnectionHealth.model_validate(_health_payload(error="boom"))


def test_connection_health_accepts_maximum_text_lengths():
    text = "x" * MAX_HEALTH_TEXT_LENGTH
    health = ConnectionHealth.model_validate(_health_payload(detail=text, human_action=text))

    assert health.detail == text
    assert health.human_action == text


@pytest.mark.parametrize("field", ["detail", "human_action"])
def test_connection_health_rejects_text_over_the_limit(field: str):
    with pytest.raises(ValidationError, match=f"at most {MAX_HEALTH_TEXT_LENGTH} characters"):
        ConnectionHealth.model_validate(
            _health_payload(**{field: "x" * (MAX_HEALTH_TEXT_LENGTH + 1)})
        )


def test_connection_health_human_action_defaults_to_none():
    payload = _health_payload()
    payload.pop("human_action")

    assert ConnectionHealth.model_validate(payload).human_action is None


def test_connection_health_facts_are_flat_and_typed():
    facts = {"text": "value", "integer": 3, "decimal": 1.5, "flag": True, "empty": None}
    health = ConnectionHealth.model_validate(_health_payload(facts=facts))

    assert health.facts == facts
    assert isinstance(health.facts["flag"], bool)


def test_connection_health_facts_default_to_an_empty_mapping():
    payload = _health_payload()
    payload.pop("facts")

    assert ConnectionHealth.model_validate(payload).facts == {}


def test_connection_health_accepts_thirty_two_facts():
    facts = {f"field_{index}": index for index in range(MAX_HEALTH_FACTS)}

    health = ConnectionHealth.model_validate(_health_payload(facts=facts))

    assert len(health.facts) == MAX_HEALTH_FACTS


def test_connection_health_rejects_more_than_thirty_two_facts():
    facts = {f"field_{index}": index for index in range(MAX_HEALTH_FACTS + 1)}

    with pytest.raises(ValidationError, match="at most 32 keys"):
        ConnectionHealth.model_validate(_health_payload(facts=facts))


@pytest.mark.parametrize("value", [{"nested": "object"}, ["list"], ("tuple",)])
def test_connection_health_rejects_nested_facts(value):
    with pytest.raises(ValidationError, match="facts"):
        ConnectionHealth.model_validate(_health_payload(facts={"bad": value}))


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_connection_health_rejects_non_finite_numbers(value: float):
    with pytest.raises(ValidationError, match="finite number"):
        ConnectionHealth.model_validate(_health_payload(facts={"bad": value}))


def test_connection_health_serialises_checked_at_as_a_json_string():
    health = ConnectionHealth.model_validate(_health_payload())

    dumped = health.model_dump(mode="json")

    assert isinstance(dumped["checked_at"], str)
    assert datetime.fromisoformat(dumped["checked_at"]).tzinfo is not None


def test_connection_health_rejects_a_non_object():
    with pytest.raises(ConnectionHealthError) as caught:
        parse_connection_health("not-an-object")

    assert caught.value.code == CONNECTION_HEALTH_MALFORMED


def test_connection_health_builder_sets_now_utc_and_keeps_the_shape():
    before = datetime.now(UTC)
    wire = connection_health(
        "degraded",
        "The provider is slow.",
        human_action="Wait a few minutes.",
        facts={"latency_ms": 5_000},
    )
    after = datetime.now(UTC)

    assert wire["state"] == "degraded"
    assert wire["detail"] == "The provider is slow."
    assert wire["human_action"] == "Wait a few minutes."
    assert wire["facts"] == {"latency_ms": 5_000}
    checked_at = datetime.fromisoformat(wire["checked_at"])
    assert before <= checked_at <= after


def test_connection_health_builder_defaults_human_action_and_facts():
    wire = connection_health("ok", "Ready.")

    assert wire["human_action"] is None
    assert wire["facts"] == {}


@pytest.mark.parametrize(
    ("state", "detail"),
    [
        ("offline", "Ready."),
        ("ok", "x" * (MAX_HEALTH_TEXT_LENGTH + 1)),
    ],
)
def test_connection_health_builder_rejects_an_invalid_payload(state: str, detail: str):
    with pytest.raises(ConnectionHealthError) as caught:
        connection_health(state, detail)  # type: ignore[arg-type]

    assert caught.value.code == CONNECTION_HEALTH_MALFORMED


def test_connection_health_builder_round_trips_through_json():
    wire = connection_health(
        "misconfigured",
        "The API key is missing.",
        human_action="Add the API key in the plugin settings.",
        facts={"missing": "ACME_API_KEY", "retryable": False},
    )

    parsed = parse_connection_health(json.loads(json.dumps(wire)))

    assert isinstance(parsed, ConnectionHealth)
    assert parsed.state == "misconfigured"
    assert parsed.detail == "The API key is missing."
    assert parsed.human_action == "Add the API key in the plugin settings."
    assert parsed.facts == {"missing": "ACME_API_KEY", "retryable": False}


def test_parse_connection_health_accepts_a_validated_model():
    health = ConnectionHealth.model_validate(_health_payload(state="unreachable"))

    assert parse_connection_health(health) is health


def test_parse_connection_health_accepts_json_object_text():
    wire = connection_health("ok", "Ready.")

    parsed = parse_connection_health(json.dumps(wire))

    assert parsed.state == "ok"
    assert parsed.detail == "Ready."


@pytest.mark.parametrize(
    "value",
    [
        None,
        42,
        "not-an-object",
        [],
        {},
        {"state": "ok", "detail": "missing checked_at"},
        _health_payload(state="offline"),
        _health_payload(checked_at="2026-11-29T10:00:00"),
        _health_payload(detail="x" * (MAX_HEALTH_TEXT_LENGTH + 1)),
        _health_payload(facts={"nested": {"secret": "value"}}),
        _health_payload(extra="field"),
    ],
)
def test_parse_connection_health_raises_a_stable_code(value):
    with pytest.raises(ConnectionHealthError) as caught:
        parse_connection_health(value)

    assert caught.value.code == CONNECTION_HEALTH_MALFORMED
    assert "malformed" in str(caught.value)


def test_parse_connection_health_does_not_echo_values():
    secret = "super-secret-token"
    value = _health_payload(facts={"token": {"nested": secret}})

    with pytest.raises(ConnectionHealthError) as caught:
        parse_connection_health(value)

    assert secret not in str(caught.value)
    assert "facts" in str(caught.value)


def test_connection_health_round_trip_preserves_checked_at_instant():
    wire = connection_health("ok", "Ready.")
    parsed = parse_connection_health(wire)

    assert parsed.checked_at.utcoffset() == timedelta(0)
    assert parse_connection_health(parsed.model_dump(mode="json")).checked_at == parsed.checked_at


def test_verified_guarantees_roundtrip_without_arbitrary_structures():
    facts = {"guarantees": ["entry_expiry", "pinned_key"], "workspace_root": None}
    assert parse_connection_health(connection_health("ok", "verified", facts=facts)).facts == facts
    for invalid in (
        {"other": ["one"]}, {"guarantees": [""]}, {"guarantees": ["one", "one"]},
        {"guarantees": ["a" * 201]}, {"guarantees": [str(i) for i in range(65)]},
    ):
        with pytest.raises(ValueError):
            ConnectionHealth.model_validate(_health_payload(facts=invalid))
