"""Optional ``manifest.routines``: recurring work born in one domain."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

import nutria_plugin
from nutria_plugin import PluginManifest, RoutineDescriptor, RoutineSchedule
from nutria_plugin.signing import (
    SignatureStatus,
    _canonical_payload,
    generate_keypair,
    sign_manifest,
    verify_manifest,
)

FIXTURES = Path(__file__).parent / "fixtures"

PLUGIN_ID = "nutria-instagram"
REPORT_TASK_TYPE_ID = "nutria_instagram.report"
CAPABILITY_ID = "nutria_instagram.report.read"
ROUTINE_ID = "nutria_instagram.monday_report"

TASK_TYPE = {
    "id": REPORT_TASK_TYPE_ID,
    "label": {"es": "Informe", "en": "Report"},
    "description": "Build the weekly Instagram report.",
    "recommended_power": "habitual",
    "covers": {"capabilities": [CAPABILITY_ID]},
}

ROUTINE = {
    "id": ROUTINE_ID,
    "task_type": REPORT_TASK_TYPE_ID,
    "label": {"es": "Informe del lunes", "en": "Monday report"},
    "description": "Weekly Instagram report for the team group.",
    "objective": "Prepare last week's Instagram report for the team group.",
    "default_schedule": {"cadence": "weekly", "weekday": "monday", "time": "09:00"},
    "default_enabled": False,
}


def _capability() -> dict:
    return {
        "id": CAPABILITY_ID,
        "title": "Read Instagram report data",
        "description": "Read the account data used to build a report.",
        "domains": ["content"],
        "effect": "read",
        "effect_scope": "world",
        "tool": "read_report_data",
        "connection_id": "nutria_instagram",
        "requirements": {
            "authority": "read",
            "audience": ["private_internal", "team_internal"],
        },
        "exposure": "model",
        "produces": [
            {
                "result_path": ".output",
                "resource_type": "nutria_instagram.output",
                "output_name": "output",
                "data_class": "non_personal",
            }
        ],
    }


def _manifest(**overrides) -> dict:
    payload = {
        "schema_version": "6.0",
        "id": PLUGIN_ID,
        "name": "Nutria Instagram",
        "version": "0.1.0",
        "description": "Instagram reports for the team.",
        "author": "Nutria",
        "runtime_types": ["remote_mcp"],
        "capabilities": [_capability()],
        "world_providers": [
            {
                "id": "nutria_instagram",
                "title": "Nutria Instagram",
                "description": "Authoritative Instagram report data.",
                "connection_id": "nutria_instagram",
                "resource_types": [
                    {
                        "id": "nutria_instagram.output",
                        "title": "Output",
                        "description": "One Instagram report output.",
                        "identity_fields": ["id"],
                    }
                ],
            }
        ],
        "task_types": [copy.deepcopy(TASK_TYPE)],
    }
    payload.update(overrides)
    return payload


def _routine(**overrides) -> dict:
    payload = copy.deepcopy(ROUTINE)
    payload.update(overrides)
    return payload


def test_types_are_exported() -> None:
    assert "RoutineDescriptor" in nutria_plugin.__all__
    assert "RoutineSchedule" in nutria_plugin.__all__
    assert RoutineDescriptor.model_config["extra"] == "forbid"
    assert RoutineSchedule.model_config["extra"] == "forbid"


def test_absent_routines_not_serialized() -> None:
    manifest = PluginManifest.model_validate(_manifest())
    assert manifest.routines is None
    assert manifest.model_dump(mode="json")["routines"] is None
    assert "routines" not in manifest.model_dump(mode="json", exclude_none=True)
    assert "routines" not in manifest.model_dump(mode="json", exclude_defaults=True)


def test_explicit_null_routines_is_not_stated() -> None:
    manifest = PluginManifest.model_validate(_manifest(routines=None))
    assert manifest.routines is None
    assert "routines" not in manifest.model_dump(mode="json", exclude_none=True)


def test_empty_routines_rejected() -> None:
    with pytest.raises(ValidationError, match="routines must not be empty"):
        PluginManifest.model_validate(_manifest(routines=[]))


@pytest.mark.parametrize(
    "schedule",
    [
        {"cadence": "weekly", "weekday": "monday", "time": "09:00"},
        {"cadence": "daily", "time": "08:30"},
        {"cadence": "monthly", "day_of_month": 1, "time": "00:00"},
        {"cadence": "monthly", "day_of_month": 28, "time": "23:59"},
    ],
)
def test_valid_schedules_accepted(schedule: dict) -> None:
    manifest = PluginManifest.model_validate(
        _manifest(routines=[_routine(default_schedule=schedule)])
    )
    routine = manifest.routines[0]
    assert routine.default_schedule.cadence == schedule["cadence"]
    assert routine.default_schedule.time == schedule["time"]
    assert routine.default_schedule.weekday == schedule.get("weekday")
    assert routine.default_schedule.day_of_month == schedule.get("day_of_month")


@pytest.mark.parametrize(
    "schedule",
    [
        {"cadence": "weekly", "time": "09:00"},
        {"cadence": "weekly", "weekday": "monday", "day_of_month": 1, "time": "09:00"},
        {"cadence": "daily", "weekday": "monday", "time": "09:00"},
        {"cadence": "daily", "day_of_month": 1, "time": "09:00"},
        {"cadence": "monthly", "time": "09:00"},
        {"cadence": "monthly", "weekday": "monday", "day_of_month": 1, "time": "09:00"},
        {"cadence": "yearly", "time": "09:00"},
        {"cadence": "daily", "time": "24:00"},
        {"cadence": "daily", "time": "9:00"},
        {"cadence": "daily", "time": "09:60"},
        {"cadence": "daily", "time": "09:00:00"},
    ],
)
def test_invalid_schedules_rejected(schedule: dict) -> None:
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(routines=[_routine(default_schedule=schedule)]))


@pytest.mark.parametrize("day", [0, 29, -1, "15", True])
def test_invalid_day_of_month_rejected(day: object) -> None:
    schedule = {"cadence": "monthly", "day_of_month": day, "time": "09:00"}
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(routines=[_routine(default_schedule=schedule)]))


def test_weekday_rule_error_names_weekday() -> None:
    schedule = {"cadence": "weekly", "time": "09:00"}
    with pytest.raises(ValidationError, match="weekday"):
        PluginManifest.model_validate(_manifest(routines=[_routine(default_schedule=schedule)]))
    schedule = {
        "cadence": "daily",
        "weekday": "monday",
        "time": "09:00",
    }
    with pytest.raises(ValidationError, match="weekday"):
        PluginManifest.model_validate(_manifest(routines=[_routine(default_schedule=schedule)]))


def test_day_of_month_rule_error_names_day_of_month() -> None:
    schedule = {"cadence": "monthly", "time": "09:00"}
    with pytest.raises(ValidationError, match="day_of_month"):
        PluginManifest.model_validate(_manifest(routines=[_routine(default_schedule=schedule)]))


def test_unknown_task_type_rejected() -> None:
    routine = _routine(task_type="nutria_instagram.unknown")
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(routines=[routine]))
    message = str(excinfo.value)
    assert ROUTINE_ID in message
    assert "nutria_instagram.unknown" in message
    assert "task_type" in message


def test_routine_requires_task_type_declared_in_manifest() -> None:
    manifest = _manifest(routines=[_routine()])
    manifest["task_types"] = None
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(manifest)
    assert REPORT_TASK_TYPE_ID in str(excinfo.value)


def test_foreign_prefix_rejected() -> None:
    routine = _routine(id="other_plugin.monday_report")
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(routines=[routine]))
    message = str(excinfo.value)
    assert "other_plugin.monday_report" in message
    assert "prefix" in message
    assert "nutria_instagram" in message


def test_hyphenated_plugin_id_uses_underscore_prefix() -> None:
    manifest = PluginManifest.model_validate(_manifest(routines=[_routine()]))
    assert manifest.id == "nutria-instagram"
    assert manifest.routines[0].id == "nutria_instagram.monday_report"
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(
            _manifest(routines=[_routine(id="nutria-instagram.monday_report")])
        )


def test_duplicate_routine_id_rejected() -> None:
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(routines=[_routine(), _routine()]))
    message = str(excinfo.value)
    assert ROUTINE_ID in message
    assert "duplicate" in message.lower()


@pytest.mark.parametrize("objective", ["", "x" * 1001])
def test_objective_length_bounded(objective: str) -> None:
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(routines=[_routine(objective=objective)]))


@pytest.mark.parametrize("objective", ["x", "x" * 1000])
def test_objective_length_accepted(objective: str) -> None:
    manifest = PluginManifest.model_validate(_manifest(routines=[_routine(objective=objective)]))
    assert manifest.routines[0].objective == objective


@pytest.mark.parametrize("description", ["", "x" * 501])
def test_description_length_bounded(description: str) -> None:
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(routines=[_routine(description=description)]))


def test_label_requires_es_or_en() -> None:
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(
            _manifest(routines=[_routine(label={"fr": "Rapport du lundi"})])
        )
    message = str(excinfo.value)
    assert "label" in message
    assert "es" in message and "en" in message


def test_label_values_are_bounded() -> None:
    for label in ({}, {"es": ""}, {"es": "x" * 81}, {"en": "x" * 80, "fr": ""}):
        with pytest.raises(ValidationError):
            PluginManifest.model_validate(_manifest(routines=[_routine(label=label)]))


def test_default_enabled_defaults_false() -> None:
    routine = _routine()
    routine.pop("default_enabled")
    manifest = PluginManifest.model_validate(_manifest(routines=[routine]))
    assert manifest.routines[0].default_enabled is False


def test_default_enabled_true_accepted() -> None:
    manifest = PluginManifest.model_validate(_manifest(routines=[_routine(default_enabled=True)]))
    assert manifest.routines[0].default_enabled is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"unexpected": True},
        {"id": "Nutria_Instagram.Monday"},
        {"id": "nutria_instagram"},
        {"id": "nutria_instagram." + "x" * 65},
        {"task_type": "not_dotted"},
    ],
)
def test_descriptor_shape_rejected(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(routines=[_routine(**overrides)]))


def test_unknown_schedule_keys_rejected() -> None:
    schedule = {
        "cadence": "weekly",
        "weekday": "monday",
        "time": "09:00",
        "extra": True,
    }
    with pytest.raises(ValidationError, match="extra"):
        PluginManifest.model_validate(_manifest(routines=[_routine(default_schedule=schedule)]))


def test_round_trip_and_signing(tmp_path: Path, monkeypatch) -> None:
    manifest = PluginManifest.model_validate(_manifest(routines=[_routine()]))
    routine = manifest.routines[0]
    assert routine.id == ROUTINE_ID
    assert routine.task_type == REPORT_TASK_TYPE_ID
    assert routine.label == {"es": "Informe del lunes", "en": "Monday report"}
    assert routine.description == "Weekly Instagram report for the team group."
    assert routine.objective == ("Prepare last week's Instagram report for the team group.")
    assert routine.default_enabled is False

    plain = manifest.model_dump(mode="json")
    assert plain["routines"][0]["default_schedule"] == {
        "cadence": "weekly",
        "time": "09:00",
        "weekday": "monday",
        "day_of_month": None,
    }
    restored = PluginManifest.from_json_bytes(json.dumps(plain).encode("utf-8"))
    assert restored == manifest

    excluded = manifest.model_dump(mode="json", exclude_none=True)
    assert "day_of_month" not in excluded["routines"][0]["default_schedule"]
    assert "weekday" in excluded["routines"][0]["default_schedule"]
    restored_excluded = PluginManifest.from_json_bytes(json.dumps(excluded).encode("utf-8"))
    assert restored_excluded == manifest

    target = tmp_path / "plugin.json"
    manifest.to_file(target)
    assert PluginManifest.from_file(target) == manifest

    private_key, public_key = generate_keypair()
    signed = copy.deepcopy(excluded)
    signed["signature"] = sign_manifest(signed, private_key)
    monkeypatch.setenv("NUTRIA_PLUGIN_TRUSTED_KEYS", json.dumps([public_key]))
    assert verify_manifest(signed) == SignatureStatus.VERIFIED
    revalidated = PluginManifest.model_validate(signed)
    assert revalidated.signature == signed["signature"]
    assert revalidated.model_dump(exclude={"signature"}) == manifest.model_dump(
        exclude={"signature"}
    )


@pytest.mark.parametrize(
    "fixture,raw_sha256,dump_sha256,file_sha256",
    [
        (
            "manifest_0_9_mrw.json",
            "c5a70ede713cc935563257b6a23da256982057faa090507588d6a1fa92b17e55",
            "e6ee1d5069de19049e1c38a64b6f1f80beb6a2e450f3acde395145ba31ef57f3",
            "7d39651df3565089e0e3bb15f91ea739ea9661232cc521fd610aeb72f905877d",
        ),
        (
            "manifest_0_10_email.json",
            "dc478ac24769e10ea27d9bfc22f1884f6cf16f18ef1030f2279c93ed8c1dcf42",
            "0808d81fe2220bae32aa2bdc5506253cca0103aa87f439caf693a80a24fd8b3c",
            "c9c14acadd642619008ddc44a3f64906f271273e94ef936b0728158030a6fb9c",
        ),
        (
            "manifest_0_13_wordpress_server.json",
            "43c13f3d245718dfc154964059f3cd927e427f27eb839b6a10ff9f49f4d891d3",
            "1461f0037f708709126dbe02a462c58838b74426806aac87c1fff46378c7e61a",
            "3c3ff4ab4645d4da640a6b8b748462e6f8ca3de80711539d7d89473da784dc63",
        ),
    ],
)
def test_older_manifests_keep_byte_identical_payload_with_routines_absent(
    fixture: str, raw_sha256: str, dump_sha256: str, file_sha256: str, tmp_path: Path
) -> None:
    raw = json.loads((FIXTURES / fixture).read_text(encoding="utf-8"))
    manifest = PluginManifest.model_validate(raw)
    assert manifest.routines is None
    assert hashlib.sha256(_canonical_payload(raw)).hexdigest() == raw_sha256
    dumped = manifest.model_dump(mode="json", exclude_none=True)
    assert "routines" not in dumped
    assert hashlib.sha256(_canonical_payload(dumped)).hexdigest() == dump_sha256
    target = tmp_path / "plugin.json"
    manifest.to_file(target)
    assert hashlib.sha256(target.read_bytes()).hexdigest() == file_sha256
