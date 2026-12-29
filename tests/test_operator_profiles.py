"""UNIX server operator profiles, entries, health facts and independent layers."""

from __future__ import annotations

import copy
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

import nutria_plugin
from nutria_plugin import (
    OPERATOR_CERTIFICATE_EXPIRED,
    OPERATOR_DOMAIN_DIRTY,
    OPERATOR_ENTRY_CONFORMANCE_VECTORS,
    OPERATOR_ENTRY_EXPIRED,
    OPERATOR_ENTRY_INVALID_WINDOW,
    OPERATOR_ENTRY_LAYER_UNSUPPORTED,
    OPERATOR_ENTRY_MALFORMED,
    OPERATOR_ENTRY_PROFILE_MISMATCH,
    OPERATOR_ENTRY_REVOKED,
    OPERATOR_ERROR_CODES,
    OPERATOR_EXTERNAL_ORIGIN,
    OPERATOR_FILE_CLAIMED,
    OPERATOR_GRANT_EXCEEDED,
    OPERATOR_HEALTH_FACTS_CONFORMANCE_VECTORS,
    OPERATOR_LAYER_MAX_WINDOW_SECONDS,
    OPERATOR_LAYER_NOT_GRANTED,
    OPERATOR_NOT_GRANTED,
    OPERATOR_PATH_CONFORMANCE_VECTORS,
    OPERATOR_PATH_OUTSIDE_WORKSPACE_ROOT,
    OPERATOR_PROFILE_BINDING_INVALID,
    OPERATOR_PROFILE_BINDING_MISSING,
    OPERATOR_PROFILE_CONFORMANCE_VECTORS,
    OPERATOR_PROFILE_DUPLICATE_ID,
    OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE,
    OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY,
    OPERATOR_ROLLBACK_CONFLICT,
    OperatorConnectionMode,
    OperatorEntry,
    OperatorEntryError,
    OperatorHealthFacts,
    OperatorHealthFactsError,
    OperatorLayer,
    OperatorPathError,
    OperatorProfile,
    OperatorProfileBindingError,
    OperatorProfileError,
    OperatorRoleMap,
    OperatorSettingsSlot,
    PluginManifest,
    assert_operator_profiles,
    bind_operator_profile,
    bound_fingerprint,
    check_operator_entry,
    check_operator_health_facts,
    check_operator_profile,
    check_operator_profiles,
    normalize_operator_layer,
    operator_absolute_path,
    operator_layer_name,
    operator_path_within,
    operator_window_seconds,
    parse_operator_entry,
    parse_operator_health_facts,
    structural_fingerprint,
)
from nutria_plugin.operator import (
    _OPERATOR_VECTOR_CAPABILITIES,
    _operator_entry_payload,
    _operator_health_facts_payload,
    _operator_profile_payload,
)

FIXTURE = Path(__file__).parent / "fixtures" / "manifest_0_17_unix_server.json"


def _fixture_payload() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_path_vectors_match_the_reference_rule() -> None:
    for vector in OPERATOR_PATH_CONFORMANCE_VECTORS:
        if "violation" in vector:
            with pytest.raises(OperatorPathError) as error:
                operator_absolute_path(vector["workspace_root"], vector["path"])
            assert error.value.code == vector["violation"], vector["name"]
        else:
            assert (
                operator_absolute_path(vector["workspace_root"], vector["path"]).as_posix()
                == vector["absolute"]
            ), vector["name"]


def test_path_containment_rejects_prefix_lookalikes() -> None:
    assert operator_path_within("/srv/site", "uploads/theme") is True
    assert operator_path_within("/srv/site", "/srv/site") is True
    assert operator_path_within("/srv/site", "/srv/site-other") is False
    assert operator_path_within("/srv/site", "uploads/../../etc/passwd") is False


def test_profile_vectors_match_the_reference_rule() -> None:
    for vector in OPERATOR_PROFILE_CONFORMANCE_VECTORS:
        violations = check_operator_profile(
            vector["profile"], capabilities=vector["capabilities"]
        )
        assert violations == vector["violations"], vector["name"]


def test_entry_vectors_match_the_reference_rule() -> None:
    for vector in OPERATOR_ENTRY_CONFORMANCE_VECTORS:
        violations = check_operator_entry(vector["entry"])
        assert violations == vector["violations"], vector["name"]


def test_health_fact_vectors_match_the_reference_rule() -> None:
    for vector in OPERATOR_HEALTH_FACTS_CONFORMANCE_VECTORS:
        violations = check_operator_health_facts(vector["facts"])
        assert violations == vector["violations"], vector["name"]


def test_the_sample_manifest_validates_and_has_stable_fingerprints() -> None:
    manifest = PluginManifest.from_file(FIXTURE)
    profile = manifest.operator_profiles[0]

    assert profile.id == "unix-server"
    assert profile.domain_ref == "external.unix"
    assert profile.workspace_root is None
    assert [int(item) for item in profile.supported_layers] == [0, 1, 2, 3]
    assert profile.roles.read == "unix.files.read"
    assert profile.roles.close == "unix.session.close"
    assert profile.roles.reconcile == "unix.server.status"
    assert profile.fingerprint() == profile.fingerprint()
    assert len(profile.fingerprint()) == 64
    assert manifest.accounts is not None
    assert manifest.accounts.mode == "multiple"


def test_the_profile_fingerprint_changes_with_a_limit() -> None:
    first = PluginManifest.from_file(FIXTURE).operator_profiles[0]
    payload = _fixture_payload()
    payload["operator_profiles"][0]["layer_configs"][1]["memory_max"] = "2G"
    second = PluginManifest.model_validate(payload).operator_profiles[0]

    assert first.fingerprint() != second.fingerprint()


def test_layers_are_independent_identity_templates_not_cumulative() -> None:
    assert [int(item) for item in OperatorLayer] == [0, 1, 2, 3]
    assert [operator_layer_name(item) for item in OperatorLayer] == [
        "observe",
        "work",
        "services",
        "administration",
    ]
    assert normalize_operator_layer("work") is OperatorLayer.WORK
    assert normalize_operator_layer(2) is OperatorLayer.SERVICES
    assert normalize_operator_layer("layer3") is OperatorLayer.ADMINISTRATION
    with pytest.raises(ValueError):
        normalize_operator_layer(4)

    profile = OperatorProfile.model_validate(
        _operator_profile_payload(supported_layers=[2], layer_configs=[])
    )
    assert profile.supports_layer(2) is True
    assert profile.supports_layer("services") is True
    assert profile.supports_layer(0) is False
    assert profile.supports_layer(1) is False
    assert profile.supports_layer(3) is False


def test_layer_defaults_and_ceilings_are_independent() -> None:
    profile = OperatorProfile.model_validate(_operator_profile_payload(layer_configs=[]))

    for layer in (0, 1, 2, 3):
        assert profile.supports_layer(layer) is True
    assert (
        profile.layer_config(0).window_default_seconds,
        profile.layer_config(0).window_max_seconds,
    ) == (3600, 7200)
    assert (
        profile.layer_config(2).window_default_seconds,
        profile.layer_config(2).window_max_seconds,
    ) == (1800, 3600)
    admin = profile.layer_config(3)
    assert (admin.window_default_seconds, admin.window_max_seconds) == (900, 1800)
    assert admin.cpu_quota and admin.memory_max and admin.tasks_max > 0
    assert OPERATOR_LAYER_MAX_WINDOW_SECONDS == {0: 7200, 1: 7200, 2: 3600, 3: 1800}


def test_manifest_rejects_an_unknown_role_capability() -> None:
    payload = _fixture_payload()
    payload["operator_profiles"][0]["roles"]["read"] = "unix.files.unknown"

    with pytest.raises(ValidationError, match=OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY):
        PluginManifest.model_validate(payload)


def test_manifest_rejects_a_public_role_capability() -> None:
    payload = _fixture_payload()
    read_capability = next(
        item for item in payload["capabilities"] if item["id"] == "unix.files.read"
    )
    read_capability["requirements"]["audience"] = ["public_customer"]

    with pytest.raises(ValidationError, match=OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE):
        PluginManifest.model_validate(payload)


def test_manifest_rejects_duplicate_profile_ids() -> None:
    payload = _fixture_payload()
    payload["operator_profiles"].append(copy.deepcopy(payload["operator_profiles"][0]))

    with pytest.raises(ValidationError, match=OPERATOR_PROFILE_DUPLICATE_ID):
        PluginManifest.model_validate(payload)


def test_bulk_paths_are_normalised_relative_to_the_workspace_root() -> None:
    profile = OperatorProfile.model_validate(_operator_profile_payload())

    assert profile.bulk_paths == ["uploads", "cache"]


def test_a_utility_profile_without_a_workspace_is_valid() -> None:
    profile = OperatorProfile.model_validate(
        _operator_profile_payload(
            workspace_root=None,
            bulk_paths=[],
            layer2_services=[],
            smoke_checks=[],
        )
    )

    assert profile.workspace_root is None
    assert profile.bulk_paths == []


def test_server_profile_is_closed_to_arbitrary_stack_settings() -> None:
    for field in ("deployment", "framework", "service_login", "product", "schema"):
        with pytest.raises(ValidationError):
            OperatorProfile.model_validate(_operator_profile_payload(**{field: "arbitrary"}))


def test_settings_slots_are_only_workspace_root_site_urls_service_and_log_path() -> None:
    assert {slot.value for slot in OperatorSettingsSlot} == {
        "workspace_root",
        "site_urls",
        "service",
        "log_path",
    }
    with pytest.raises(ValidationError):
        OperatorProfile.model_validate(
            _operator_profile_payload(settings_slots=["unbound_path"])
        )


def test_assert_operator_profiles_names_every_violation() -> None:
    with pytest.raises(OperatorProfileError) as error:
        assert_operator_profiles(
            [_operator_profile_payload(id="Invalid")],
            capabilities=_OPERATOR_VECTOR_CAPABILITIES,
        )

    assert any(
        item.startswith("OPERATOR_PROFILE_MALFORMED") for item in error.value.violations
    )


def test_operator_runtime_error_codes_are_the_closed_set() -> None:
    assert OPERATOR_ERROR_CODES == {
        OPERATOR_FILE_CLAIMED,
        OPERATOR_DOMAIN_DIRTY,
        OPERATOR_ROLLBACK_CONFLICT,
        OPERATOR_EXTERNAL_ORIGIN,
        OPERATOR_GRANT_EXCEEDED,
        OPERATOR_NOT_GRANTED,
        OPERATOR_ENTRY_EXPIRED,
        OPERATOR_ENTRY_REVOKED,
        OPERATOR_LAYER_NOT_GRANTED,
        OPERATOR_CERTIFICATE_EXPIRED,
    }
    assert "OPERATOR_LAYER_NOT_GRANTED" in OPERATOR_ERROR_CODES
    assert "OPERATOR_CERTIFICATE_EXPIRED" in OPERATOR_ERROR_CODES
    assert "OPERATOR_FILE_CLAIMED" in OPERATOR_ERROR_CODES


def test_manifest_without_operator_profiles_stays_valid() -> None:
    payload = _fixture_payload()
    del payload["operator_profiles"]

    manifest = PluginManifest.model_validate(payload)
    assert manifest.operator_profiles == []


def test_duplicate_profile_ids_are_found_without_a_manifest() -> None:
    profile = _operator_profile_payload()

    assert check_operator_profiles([profile, profile]) == [
        f"{OPERATOR_PROFILE_DUPLICATE_ID}:{profile['id']}"
    ]


def _slotted_payload() -> dict:
    payload = _operator_profile_payload()
    payload["settings_slots"] = [
        "workspace_root",
        "site_urls",
        "service",
        "log_path",
    ]
    return payload


def _settings(workspace_root: str = "/srv/unix-server") -> dict:
    return {
        "workspace_root": workspace_root,
        "site_urls": ["https://nutrivip.es/", "https://nutrivip.es/tienda/"],
        "service": "cron",
        "log_path": "/var/log/auth.log",
    }


def test_settings_slots_bind_every_store_value() -> None:
    bound = bind_operator_profile(_slotted_payload(), _settings())

    assert check_operator_profile(bound) == []
    assert bound.workspace_root == "/srv/unix-server"
    assert [item.url for item in bound.smoke_checks if item.kind == "url_status"] == [
        "https://nutrivip.es/",
        "https://nutrivip.es/tienda/",
    ]
    assert [item.id for item in bound.smoke_checks if item.kind == "url_status"] == [
        "home-status",
        "tienda-status",
    ]
    service = next(item for item in bound.smoke_checks if item.kind == "service_active")
    assert service.service == "cron"
    log = next(item for item in bound.smoke_checks if item.kind == "log_no_new_pattern")
    assert log.path == "/var/log/auth.log"


def test_workspace_root_none_can_be_bound_for_a_utility_without_bulk_paths() -> None:
    payload = _slotted_payload()
    payload["bulk_paths"] = []
    bound = bind_operator_profile(payload, {**_settings(), "workspace_root": None})

    assert bound.workspace_root is None


def test_log_path_none_removes_the_log_check() -> None:
    bound = bind_operator_profile(
        _slotted_payload(), {**_settings(), "log_path": None}
    )

    assert all(item.kind != "log_no_new_pattern" for item in bound.smoke_checks)


def test_structural_fingerprint_ignores_settings_and_bound_fingerprint_tracks_them() -> None:
    profile = bind_operator_profile(_slotted_payload(), _settings())
    other = bind_operator_profile(
        _slotted_payload(),
        {
            **_settings("/srv/another-site"),
            "site_urls": ["https://example.org/"],
            "service": "sshd",
            "log_path": "/var/log/other.log",
        },
    )

    assert structural_fingerprint(profile) == structural_fingerprint(other)
    assert profile.structural_fingerprint() == other.structural_fingerprint()
    assert bound_fingerprint(profile) != bound_fingerprint(other)
    assert profile.bound_fingerprint() == bound_fingerprint(profile)
    assert profile.fingerprint() == bound_fingerprint(profile)

    changed = _slotted_payload()
    changed["layer_configs"][0]["tasks_max"] = 999
    assert structural_fingerprint(
        bind_operator_profile(changed, _settings())
    ) != structural_fingerprint(profile)


def test_a_profile_without_settings_keeps_the_plain_fingerprint() -> None:
    profile = PluginManifest.from_file(FIXTURE).operator_profiles[0]

    assert structural_fingerprint(profile) == profile.fingerprint()
    assert bound_fingerprint(profile) == profile.fingerprint()


def test_binding_requires_every_declared_slot_and_revalidates_values() -> None:
    with pytest.raises(OperatorProfileBindingError) as missing:
        bind_operator_profile(_slotted_payload(), {"workspace_root": "/srv/site"})
    assert any(
        item == f"{OPERATOR_PROFILE_BINDING_MISSING}:site_urls"
        for item in missing.value.violations
    )

    with pytest.raises(OperatorProfileBindingError) as traversal:
        bind_operator_profile(
            _slotted_payload(), {**_settings(), "workspace_root": "/srv/../etc"}
        )
    assert (
        f"{OPERATOR_PROFILE_BINDING_INVALID}:workspace_root"
        in traversal.value.violations
    )

    with pytest.raises(OperatorProfileBindingError) as relative:
        bind_operator_profile(
            _slotted_payload(), {**_settings(), "workspace_root": "srv/site"}
        )
    assert (
        f"{OPERATOR_PROFILE_BINDING_INVALID}:workspace_root"
        in relative.value.violations
    )


def test_entry_model_parses_and_normalises_the_frozen_fields() -> None:
    entry = parse_operator_entry(json.dumps(_operator_entry_payload()))

    assert isinstance(entry, OperatorEntry)
    assert entry.server_ref == "server:nutrivip:unix:1"
    assert entry.profile_id == "unix-server"
    assert entry.layer is OperatorLayer.WORK
    assert entry.window_seconds == 1800
    assert entry.host == "server.example"
    assert entry.expires_at == datetime(2026, 12, 18, 12, 30, tzinfo=UTC)
    assert entry.workspace_root == "/srv/unix-server"
    assert entry.domain_ref == "external.unix"


def test_entry_optional_fields_accept_none() -> None:
    payload = _operator_entry_payload(
        window_seconds=None, workspace_root=None, domain_ref=None
    )
    entry = OperatorEntry.model_validate(payload)

    assert entry.window_seconds is None
    assert entry.workspace_root is None
    assert entry.domain_ref is None
    assert entry.effective_window_seconds(
        OperatorProfile.model_validate(_operator_profile_payload())
    ) == 3600


@pytest.mark.parametrize(
    "overrides",
    [
        {"window_seconds": True},
        {"window_seconds": "1800"},
        {"window_seconds": 60.5},
        {"window_seconds": 0},
        {"window_seconds": 7201},
        {"layer": 4},
        {"layer": True},
        {"justification": "   "},
        {"expires_at": "2026-12-18T12:30:00"},
        {"bound_fingerprint": "short"},
        {"host": "bad host"},
        {"workspace_root": "/"},
        {"domain_ref": "not.a.domain"},
        {"extra": "field"},
    ],
)
def test_entry_rejects_malformed_fields(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        OperatorEntry.model_validate(_operator_entry_payload(**overrides))


def test_entry_duration_resolves_against_the_profile_layer() -> None:
    profile = OperatorProfile.model_validate(_operator_profile_payload())
    entry = OperatorEntry.model_validate(_operator_entry_payload(layer=2, window_seconds=None))

    assert operator_window_seconds(profile, 2) == 1800
    assert operator_window_seconds(profile, 2, 900) == 900
    assert entry.effective_window_seconds(profile) == 1800
    with pytest.raises(ValueError, match=OPERATOR_ENTRY_INVALID_WINDOW):
        operator_window_seconds(profile, 2, 3601)
    with pytest.raises(ValueError, match="OPERATOR_PROFILE_INVALID_LAYER"):
        operator_window_seconds(profile, 4)

    unrestricted = OperatorProfile.model_validate(
        _operator_profile_payload(supported_layers=[0], layer_configs=[])
    )
    with pytest.raises(ValueError, match=OPERATOR_LAYER_NOT_GRANTED):
        operator_window_seconds(unrestricted, 2)
    unsupported = OperatorEntry.model_validate(_operator_entry_payload(layer=2))
    assert check_operator_entry(unsupported, profile=unrestricted) == [
        f"{OPERATOR_ENTRY_LAYER_UNSUPPORTED}:2"
    ]
    with pytest.raises(ValueError, match=OPERATOR_LAYER_NOT_GRANTED):
        unsupported.effective_window_seconds(unrestricted)

    wrong_profile = OperatorEntry.model_validate(
        _operator_entry_payload(profile_id="other-profile")
    )
    assert check_operator_entry(wrong_profile, profile=profile) == [
        f"{OPERATOR_ENTRY_PROFILE_MISMATCH}:other-profile"
    ]
    with pytest.raises(ValueError, match=OPERATOR_ENTRY_PROFILE_MISMATCH):
        wrong_profile.effective_window_seconds(profile)


def test_entry_profile_window_maximum_is_enforced() -> None:
    profile = OperatorProfile.model_validate(
        _operator_profile_payload(
            supported_layers=[0],
            layer_configs=[
                {
                    "layer": 0,
                    "cpu_quota": "50%",
                    "memory_max": "512M",
                    "tasks_max": 128,
                    "window_default_seconds": 1800,
                    "window_max_seconds": 3600,
                }
            ],
        )
    )
    entry = _operator_entry_payload(layer=0, window_seconds=5400)

    assert check_operator_entry(entry, profile=profile) == [
        f"{OPERATOR_ENTRY_INVALID_WINDOW}:0"
    ]


def test_parse_entry_raises_stable_error() -> None:
    with pytest.raises(OperatorEntryError) as error:
        parse_operator_entry("{not json")

    assert error.value.code == OPERATOR_ENTRY_MALFORMED
    assert error.value.violations == (OPERATOR_ENTRY_MALFORMED,)


def test_health_facts_model_and_aliases_accept_both_connection_modes() -> None:
    for mode in ("existing", "managed"):
        facts = OperatorHealthFacts.model_validate(
            _operator_health_facts_payload(connection_mode=mode)
        )
        assert facts.connection_mode == mode
        assert facts.connection_mode == OperatorConnectionMode(mode)
        assert facts.layer is OperatorLayer.WORK

    parsed = parse_operator_health_facts(json.dumps(_operator_health_facts_payload()))
    assert isinstance(parsed, OperatorHealthFacts)
    assert parsed.profile_id == "unix-server"
    assert parsed.server_ref == "server:nutrivip:unix:1"
    assert parsed.host == "server.example"
    assert parsed.user == "nutria-agent-rw"
    assert parsed.workspace_root == "/srv/unix-server"
    assert parsed.bound_fingerprint == "b" * 64
    assert parsed.structural_fingerprint == "c" * 64
    assert parsed.guarantees == ["audit", "ssh_certificates", "resource_limits"]


def test_health_facts_accept_nullable_workspace_and_layer_names() -> None:
    facts = OperatorHealthFacts.model_validate(
        _operator_health_facts_payload(
            workspace_root=None, layer="administration", connection_mode="existing"
        )
    )

    assert facts.workspace_root is None
    assert facts.layer is OperatorLayer.ADMINISTRATION
    assert facts.connection_mode is OperatorConnectionMode.EXISTING


@pytest.mark.parametrize(
    "overrides",
    [
        {"connection_mode": "unknown"},
        {"workspace_root": "/"},
        {"workspace_root": "srv/site"},
        {"layer": 4},
        {"user": "Bad User"},
        {"host": "bad host"},
        {"bound_fingerprint": "short"},
        {"structural_fingerprint": "short"},
        {"guarantees": [""]},
        {"guarantees": ["audit", "audit"]},
        {"guarantees": ["audit\n"]},
        {"guarantees": ["x" * 201]},
        {"extra": "field"},
    ],
)
def test_health_facts_reject_malformed_fields(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        OperatorHealthFacts.model_validate(_operator_health_facts_payload(**overrides))


def test_parse_health_facts_raises_stable_error() -> None:
    with pytest.raises(OperatorHealthFactsError) as error:
        parse_operator_health_facts("[]")

    assert error.value.code == "OPERATOR_HEALTH_FACTS_MALFORMED"
    assert error.value.violations == ("OPERATOR_HEALTH_FACTS_MALFORMED",)


@pytest.mark.parametrize("role", ["elevate", "revoke", "list", "delete"])
def test_optional_roles_must_use_declared_internal_capabilities(role: str) -> None:
    payload = _fixture_payload()
    payload["operator_profiles"][0]["roles"][role] = "unix.files.unknown"
    with pytest.raises(ValidationError, match=OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY):
        PluginManifest.model_validate(payload)


def test_outside_workspace_root_code_is_stable() -> None:
    with pytest.raises(OperatorPathError) as error:
        operator_absolute_path("/srv/site", "/etc/passwd")
    assert error.value.code == OPERATOR_PATH_OUTSIDE_WORKSPACE_ROOT


def test_new_models_and_types_are_exported() -> None:
    expected = {
        "OperatorEntry",
        "OperatorHealthFacts",
        "OperatorConnectionMode",
        "ServerEntry",
        "ServerHealthFacts",
        "OperatorEntryError",
        "OperatorHealthFactsError",
        "OperatorProfile",
        "SessionFacts",
    }
    assert expected <= set(nutria_plugin.__all__)
    assert OperatorProfile.model_config["extra"] == "forbid"
    assert OperatorEntry.model_config["extra"] == "forbid"
    assert OperatorHealthFacts.model_config["extra"] == "forbid"
    assert OperatorRoleMap.model_fields["open"].annotation is str


def test_setup_flow_requires_operator_and_unique_declaration():
    import json
    from nutria_plugin import PluginManifest

    payload = json.loads(FIXTURE.read_text())
    flow = dict(id="setup", title="Set up", kind="operator_setup", schema_path="admin/setup.json")
    payload["admin_flows"] = [flow]
    assert PluginManifest.model_validate(payload).admin_flows[0].kind.value == "operator_setup"
    with pytest.raises(ValueError, match="operator_setup"):
        PluginManifest.model_validate({**payload, "operator_profiles": []})
    with pytest.raises(ValueError, match="operator_setup"):
        PluginManifest.model_validate({**payload, "admin_flows": [flow, flow]})
