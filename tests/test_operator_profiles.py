"""Level-2 server profiles (ADR-0022): one generic validator, layers, windows and binding."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from nutria_plugin import (
    OPERATOR_CERTIFICATE_EXPIRED,
    OPERATOR_DOMAIN_DIRTY,
    OPERATOR_ENTRY_EXPIRED,
    OPERATOR_ENTRY_REVOKED,
    OPERATOR_ERROR_CODES,
    OPERATOR_EXTERNAL_ORIGIN,
    OPERATOR_FILE_CLAIMED,
    OPERATOR_GRANT_EXCEEDED,
    OPERATOR_LAYER_NOT_GRANTED,
    OPERATOR_NOT_GRANTED,
    OPERATOR_PATH_CONFORMANCE_VECTORS,
    OPERATOR_PATH_OUTSIDE_APPLICATION_ROOT,
    OPERATOR_PROFILE_CONFORMANCE_VECTORS,
    OPERATOR_PROFILE_DUPLICATE_ID,
    OPERATOR_PROFILE_BINDING_INVALID,
    OPERATOR_PROFILE_BINDING_MISSING,
    OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE,
    OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY,
    OPERATOR_ROLLBACK_CONFLICT,
    OperatorLayer,
    OperatorPathError,
    OperatorProfile,
    OperatorProfileBindingError,
    OperatorProfileError,
    PluginManifest,
    assert_operator_profiles,
    bind_operator_profile,
    bound_fingerprint,
    check_operator_profile,
    check_operator_profiles,
    normalize_operator_layer,
    operator_absolute_path,
    operator_layer_name,
    operator_path_within,
    structural_fingerprint,
)
from nutria_plugin.operator import (
    _OPERATOR_VECTOR_CAPABILITIES,
    _operator_profile_payload,
)

FIXTURE = Path(__file__).parent / "fixtures" / "manifest_0_13_wordpress_server.json"


def _fixture_payload() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def test_path_vectors_match_the_reference_rule() -> None:
    for vector in OPERATOR_PATH_CONFORMANCE_VECTORS:
        if "violation" in vector:
            with pytest.raises(OperatorPathError) as error:
                operator_absolute_path(vector["application_root"], vector["path"])
            assert error.value.code == vector["violation"], vector["name"]
        else:
            assert (
                operator_absolute_path(vector["application_root"], vector["path"]).as_posix()
                == vector["absolute"]
            ), vector["name"]


def test_path_containment_rejects_prefix_lookalikes() -> None:
    assert operator_path_within("/var/www/site", "wp-content/themes/theme") is True
    assert operator_path_within("/var/www/site", "/var/www/site") is True
    assert operator_path_within("/var/www/site", "/var/www/site-other") is False
    assert operator_path_within("/var/www/site", "wp-content/../../etc/passwd") is False


def test_profile_vectors_match_the_reference_rule() -> None:
    for vector in OPERATOR_PROFILE_CONFORMANCE_VECTORS:
        violations = check_operator_profile(
            vector["profile"], capabilities=vector["capabilities"]
        )
        assert violations == vector["violations"], vector["name"]


def test_the_sample_manifest_validates_and_has_stable_fingerprints() -> None:
    manifest = PluginManifest.from_file(FIXTURE)
    profile = manifest.operator_profiles[0]

    assert profile.id == "wordpress-server"
    assert profile.application_kind.value == "wordpress"
    assert profile.application_user == "www-data"
    assert profile.database.kind.value == "mariadb"
    assert profile.domain_ref == "content.wordpress"
    assert profile.roles.read == "wp.theme.read"
    assert profile.roles.close == "wp.session.close"
    assert [int(item) for item in profile.supported_layers] == [0, 1]
    assert profile.fingerprint() == profile.fingerprint()
    assert len(profile.fingerprint()) == 64


def test_the_profile_fingerprint_changes_with_a_limit() -> None:
    first = PluginManifest.from_file(FIXTURE).operator_profiles[0]
    payload = _fixture_payload()
    payload["operator_profiles"][0]["layer_configs"][1]["memory_max"] = "2G"
    second = PluginManifest.model_validate(payload).operator_profiles[0]

    assert first.fingerprint() != second.fingerprint()


def test_layers_are_the_four_unix_identities() -> None:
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


def test_layer_defaults_and_ceilings_follow_adr_0022() -> None:
    profile = OperatorProfile.model_validate(_operator_profile_payload(layer_configs=[]))

    assert profile.supports_layer(0) is True
    assert profile.supports_layer("work") is True
    assert profile.supports_layer(2) is False
    observe = profile.layer_config(0)
    assert (observe.window_default_seconds, observe.window_max_seconds) == (3600, 7200)
    admin = profile.layer_config(3)
    assert admin.window_max_seconds == 1800
    assert admin.cpu_quota and admin.memory_max and admin.tasks_max > 0


def test_manifest_rejects_an_unknown_role_capability() -> None:
    payload = _fixture_payload()
    payload["operator_profiles"][0]["roles"]["read"] = "wp.theme.unknown"

    with pytest.raises(ValidationError, match=OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY):
        PluginManifest.model_validate(payload)


def test_manifest_rejects_a_public_role_capability() -> None:
    payload = _fixture_payload()
    read_capability = next(
        item for item in payload["capabilities"] if item["id"] == "wp.theme.read"
    )
    read_capability["requirements"]["audience"] = ["public_customer"]

    with pytest.raises(ValidationError, match=OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE):
        PluginManifest.model_validate(payload)


def test_manifest_rejects_duplicate_profile_ids() -> None:
    payload = _fixture_payload()
    payload["operator_profiles"].append(copy.deepcopy(payload["operator_profiles"][0]))

    with pytest.raises(ValidationError, match=OPERATOR_PROFILE_DUPLICATE_ID):
        PluginManifest.model_validate(payload)


def test_bulk_paths_are_normalised_relative_to_the_root() -> None:
    profile = OperatorProfile.model_validate(_operator_profile_payload())

    assert profile.bulk_paths == ["wp-content/uploads", "wp-content/cache"]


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
        "application_root",
        "application_user",
        "application_group",
        "site_urls",
        "service",
        "log_path",
        "database_name",
    ]
    return payload


def _settings(application_root: str = "/var/www/wordpress") -> dict:
    return {
        "application_root": application_root,
        "application_user": "www-data",
        "application_group": "www-data",
        "site_urls": ["https://nutrivip.es/", "https://nutrivip.es/tienda/"],
        "service": "php8.5-fpm",
        "log_path": "/var/log/php8.5-fpm.log",
        "database_name": "nutrivip_wp",
    }


def test_settings_slots_bind_every_store_value() -> None:
    bound = bind_operator_profile(_slotted_payload(), _settings())

    assert check_operator_profile(bound) == []
    assert bound.application_root == "/var/www/wordpress"
    assert bound.application_user == "www-data"
    assert bound.application_group == "www-data"
    assert bound.database.name == "nutrivip_wp"
    assert [item.url for item in bound.smoke_checks if item.kind == "url_status"] == [
        "https://nutrivip.es/",
        "https://nutrivip.es/tienda/",
    ]
    assert [item.id for item in bound.smoke_checks if item.kind == "url_status"] == [
        "home-status",
        "tienda-status",
    ]
    service = next(item for item in bound.smoke_checks if item.kind == "service_active")
    assert service.service == "php8.5-fpm"
    log = next(item for item in bound.smoke_checks if item.kind == "log_no_new_pattern")
    assert log.path == "/var/log/php8.5-fpm.log"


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
            **_settings("/var/www/another-wordpress"),
            "application_user": "deploy",
            "application_group": "deploy",
            "site_urls": ["https://example.org/"],
            "service": "php8.4-fpm",
            "log_path": "/var/log/other-php.log",
            "database_name": "other_wp",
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
        bind_operator_profile(_slotted_payload(), {"application_root": "/var/www/site"})
    assert any(
        item == f"{OPERATOR_PROFILE_BINDING_MISSING}:application_user"
        for item in missing.value.violations
    )

    with pytest.raises(OperatorProfileBindingError) as traversal:
        bind_operator_profile(
            _slotted_payload(), {**_settings(), "application_root": "/var/www/../etc"}
        )
    assert (
        f"{OPERATOR_PROFILE_BINDING_INVALID}:application_root"
        in traversal.value.violations
    )

    with pytest.raises(OperatorProfileBindingError) as relative:
        bind_operator_profile(
            _slotted_payload(), {**_settings(), "application_root": "www/site"}
        )
    assert (
        f"{OPERATOR_PROFILE_BINDING_INVALID}:application_root"
        in relative.value.violations
    )


def test_the_old_path_operation_schema_is_gone() -> None:
    # ADR-0022 removed it without a shim: these names must not come back.
    import nutria_plugin
    import nutria_plugin.operator as operator_module

    for name in (
        "OperatorDomainPath",
        "OperatorPathOperation",
        "OperatorUserMode",
        "OperatorCommand",
        "OperatorCommandPlaceholder",
        "OperatorPlaceholderType",
        "OperatorOnboarding",
        "OperatorGitSpec",
        "OperatorExternalLogTailCheck",
        "render_operator_argv",
        "operator_declared_path",
    ):
        assert not hasattr(operator_module, name), name
        assert not hasattr(nutria_plugin, name), name
    assert not hasattr(operator_module, "OperatorCommandError")


def test_outside_application_root_code_is_stable() -> None:
    with pytest.raises(OperatorPathError) as error:
        operator_absolute_path("/var/www/site", "/etc/passwd")
    assert error.value.code == OPERATOR_PATH_OUTSIDE_APPLICATION_ROOT
