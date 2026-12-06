"""Level-2 operator profiles: one generic validator, path safety and exact command rendering."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from nutria_plugin import (
    OPERATOR_COMMAND_INVALID_VALUE,
    OPERATOR_COMMAND_MISSING_VALUE,
    OPERATOR_COMMAND_UNKNOWN_VALUE,
    OPERATOR_DOMAIN_DIRTY,
    OPERATOR_ENTRY_EXPIRED,
    OPERATOR_ENTRY_REVOKED,
    OPERATOR_ERROR_CODES,
    OPERATOR_EXTERNAL_ORIGIN,
    OPERATOR_FILE_CLAIMED,
    OPERATOR_GRANT_EXCEEDED,
    OPERATOR_NOT_GRANTED,
    OPERATOR_PATH_CONFORMANCE_VECTORS,
    OPERATOR_PROFILE_CONFORMANCE_VECTORS,
    OPERATOR_PROFILE_CLAIMS_DIR_NOT_EXCLUDED,
    OPERATOR_PROFILE_CLAIMS_DIR_OUTSIDE_DOMAIN,
    OPERATOR_PROFILE_DISPOSABLE_OVERLAPS_CLAIMS,
    OPERATOR_PROFILE_DUPLICATE_ID,
    OPERATOR_PROFILE_BINDING_INVALID,
    OPERATOR_PROFILE_BINDING_MISSING,
    OPERATOR_PROFILE_EXTERNAL_LOG_INSIDE_DOMAIN,
    OPERATOR_PROFILE_GIT_EXCLUDE_OUTSIDE_DOMAIN,
    OPERATOR_PROFILE_ROOT_PATH_INVALID,
    OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE,
    OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY,
    OPERATOR_PROFILE_SMOKE_PATH_OUTSIDE_DOMAIN,
    OPERATOR_ROLLBACK_CONFLICT,
    OperatorCommand,
    OperatorCommandError,
    OperatorDomainPath,
    OperatorExternalLogTailCheck,
    OperatorPathError,
    OperatorProfileBindingError,
    OperatorProfileError,
    PluginManifest,
    assert_operator_profiles,
    bind_operator_profile,
    bound_fingerprint,
    check_operator_profile,
    check_operator_profiles,
    operator_absolute_path,
    operator_declared_path,
    operator_path_within,
    render_operator_argv,
    structural_fingerprint,
)
from nutria_plugin.operator import (
    _OPERATOR_VECTOR_CAPABILITIES,
    _operator_profile_payload,
)

FIXTURE = Path(__file__).parent / "fixtures" / "manifest_0_12_wp_child_theme.json"


def _fixture_payload() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def _fixture_profile() -> dict:
    return _fixture_payload()["operator_profiles"][0]


def test_path_vectors_match_the_reference_rule() -> None:
    for vector in OPERATOR_PATH_CONFORMANCE_VECTORS:
        if "violation" in vector:
            with pytest.raises(OperatorPathError) as error:
                operator_absolute_path(vector["domain_root"], vector["path"])
            assert error.value.code == vector["violation"], vector["name"]
        else:
            assert (
                operator_absolute_path(vector["domain_root"], vector["path"]).as_posix()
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

    assert profile.id == "wp-child-theme"
    assert profile.domain_ref == "content.wordpress"
    assert profile.roles.read == "wp.theme.read"
    assert profile.roles.close == "wp.session.close"
    assert profile.fingerprint() == profile.fingerprint()
    assert len(profile.fingerprint()) == 64
    assert profile.sticky_paths() == ["wp-content/themes/nutrivip-child"]


def test_the_profile_fingerprint_changes_with_the_profile() -> None:
    first = PluginManifest.from_file(FIXTURE).operator_profiles[0]
    payload = _fixture_payload()
    payload["operator_profiles"][0]["commands"][0]["argv"].append("--short")
    second = PluginManifest.model_validate(payload).operator_profiles[0]

    assert first.fingerprint() != second.fingerprint()


def test_manifest_rejects_an_unknown_role_capability() -> None:
    payload = _fixture_payload()
    payload["operator_profiles"][0]["roles"]["read"] = "wp.theme.unknown"

    with pytest.raises(
        ValidationError, match=OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY
    ):
        PluginManifest.model_validate(payload)


def test_manifest_rejects_a_public_role_capability() -> None:
    payload = _fixture_payload()
    read_capability = next(
        item for item in payload["capabilities"] if item["id"] == "wp.theme.read"
    )
    read_capability["requirements"]["audience"] = ["public_customer"]

    with pytest.raises(
        ValidationError, match=OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE
    ):
        PluginManifest.model_validate(payload)


def test_manifest_rejects_duplicate_profile_ids() -> None:
    payload = _fixture_payload()
    payload["operator_profiles"].append(copy.deepcopy(payload["operator_profiles"][0]))

    with pytest.raises(ValidationError, match=OPERATOR_PROFILE_DUPLICATE_ID):
        PluginManifest.model_validate(payload)


def test_claims_directory_must_be_inside_the_domain_and_excluded_from_git() -> None:
    outside = check_operator_profile(
        _operator_profile_payload(claims_dir="/etc/nutria-claims"),
        capabilities=_OPERATOR_VECTOR_CAPABILITIES,
    )
    assert any(
        item.startswith(OPERATOR_PROFILE_CLAIMS_DIR_OUTSIDE_DOMAIN) for item in outside
    )

    not_excluded = check_operator_profile(
        _operator_profile_payload(git={"baseline": "HEAD", "excludes": []}),
        capabilities=_OPERATOR_VECTOR_CAPABILITIES,
    )
    assert any(
        item.startswith(OPERATOR_PROFILE_CLAIMS_DIR_NOT_EXCLUDED) for item in not_excluded
    )


def test_git_excludes_and_smoke_logs_stay_inside_the_domain() -> None:
    violations = check_operator_profile(
        _operator_profile_payload(
            git={"baseline": "HEAD", "excludes": [".nutria", "/etc"]},
            smoke_checks=[
                {
                    "id": "php-fatal",
                    "kind": "log_no_new_pattern",
                    "path": "/etc/passwd",
                    "pattern": "root",
                }
            ],
        ),
        capabilities=_OPERATOR_VECTOR_CAPABILITIES,
    )

    assert any(
        item.startswith(OPERATOR_PROFILE_GIT_EXCLUDE_OUTSIDE_DOMAIN) for item in violations
    )
    assert any(
        item.startswith(OPERATOR_PROFILE_SMOKE_PATH_OUTSIDE_DOMAIN) for item in violations
    )


def test_disposable_paths_cannot_contain_the_claims_directory() -> None:
    violations = check_operator_profile(
        _operator_profile_payload(
            domain_paths=[{"path": ".nutria", "operations": ["read", "delete"]}],
            disposable_paths=[".nutria/claims/cache"],
            git={"baseline": "HEAD", "excludes": [".nutria"]},
        ),
        capabilities=_OPERATOR_VECTOR_CAPABILITIES,
    )

    assert any(
        item.startswith(OPERATOR_PROFILE_DISPOSABLE_OVERLAPS_CLAIMS)
        for item in violations
    )


def test_duplicate_operations_are_rejected() -> None:
    violations = check_operator_profile(
        _operator_profile_payload(
            domain_paths=[
                {
                    "path": "wp-content/themes/nutrivip-child",
                    "operations": ["read", "read"],
                }
            ]
        ),
        capabilities=_OPERATOR_VECTOR_CAPABILITIES,
    )

    assert any("OPERATOR_PROFILE_DUPLICATE_OPERATION" in item for item in violations)


def test_assert_operator_profiles_names_every_violation() -> None:
    with pytest.raises(OperatorProfileError) as error:
        assert_operator_profiles(
            [_operator_profile_payload(id="Invalid")],
            capabilities=_OPERATOR_VECTOR_CAPABILITIES,
        )

    assert any(
        item.startswith("OPERATOR_PROFILE_MALFORMED") for item in error.value.violations
    )


def test_render_operator_argv_fills_typed_placeholders() -> None:
    commit = OperatorCommand(
        id="git-commit",
        argv=["git", "-C", "{domain}", "commit", "-m", "{message}"],
        placeholders=[
            {"name": "domain", "type": "domain_root"},
            {"name": "message", "type": "text"},
        ],
        mode="rw",
        completion_basis="confirmed_mutation",
    )
    assert render_operator_argv(
        commit, {"message": "Fix the header"}, domain_root="/var/www/site"
    ) == ["git", "-C", "/var/www/site", "commit", "-m", "Fix the header"]

    read_file = OperatorCommand(
        id="read-file",
        argv=["cat", "{file}"],
        placeholders=[{"name": "file", "type": "domain_path"}],
        mode="ro",
        completion_basis="provider_outcome",
    )
    assert render_operator_argv(
        read_file,
        {"file": "wp-content/themes/child/style.css"},
        domain_root="/var/www/site",
    ) == ["cat", "/var/www/site/wp-content/themes/child/style.css"]


def test_render_operator_argv_rejects_traversal_missing_and_unknown_values() -> None:
    command = OperatorCommand(
        id="read-file",
        argv=["cat", "{file}"],
        placeholders=[{"name": "file", "type": "domain_path"}],
        mode="ro",
        completion_basis="provider_outcome",
    )

    with pytest.raises(OperatorCommandError) as traversal:
        render_operator_argv(
            command, {"file": "../../etc/passwd"}, domain_root="/var/www/site"
        )
    assert traversal.value.code == OPERATOR_COMMAND_INVALID_VALUE

    with pytest.raises(OperatorCommandError) as missing:
        render_operator_argv(command, {}, domain_root="/var/www/site")
    assert missing.value.code == OPERATOR_COMMAND_MISSING_VALUE

    with pytest.raises(OperatorCommandError) as unknown:
        render_operator_argv(
            command, {"file": "style.css", "other": "x"}, domain_root="/var/www/site"
        )
    assert unknown.value.code == OPERATOR_COMMAND_UNKNOWN_VALUE


def test_each_typed_placeholder_accepts_a_valid_value_and_rejects_another() -> None:
    cases = {
        "commit_sha": ("a" * 40, "not-a-sha"),
        "git_ref": ("main", "../main"),
        "identifier": ("theme.cache", "Not An Identifier"),
        "integer": ("42", "4.2"),
        "text": ("hello world", "bad\nvalue"),
    }
    for placeholder_type, (good, bad) in cases.items():
        command = OperatorCommand(
            id=f"echo-{placeholder_type.replace('_', '-')}",
            argv=["echo", "{value}"],
            placeholders=[{"name": "value", "type": placeholder_type}],
            mode="ro",
            completion_basis="provider_outcome",
        )
        assert render_operator_argv(command, {"value": good}) == ["echo", good]
        with pytest.raises(OperatorCommandError) as error:
            render_operator_argv(command, {"value": bad})
        assert error.value.code == OPERATOR_COMMAND_INVALID_VALUE


def test_domain_root_placeholder_is_fixed_by_the_profile() -> None:
    command = OperatorCommand(
        id="git-status",
        argv=["git", "-C", "{domain}", "status"],
        placeholders=[{"name": "domain", "type": "domain_root"}],
        mode="ro",
        completion_basis="provider_outcome",
    )

    with pytest.raises(OperatorCommandError) as error:
        render_operator_argv(
            command,
            {"domain": "/var/www/another-site"},
            domain_root="/var/www/site",
        )
    assert error.value.code == OPERATOR_COMMAND_INVALID_VALUE


def test_commands_must_pin_the_executable_and_declare_placeholders() -> None:
    with pytest.raises(ValidationError, match="FIRST_ARGUMENT_PLACEHOLDER"):
        OperatorCommand(
            id="bad",
            argv=["{command}", "status"],
            placeholders=[{"name": "command", "type": "identifier"}],
            mode="ro",
            completion_basis="provider_outcome",
        )

    with pytest.raises(ValidationError, match="DUPLICATE_PLACEHOLDER"):
        OperatorCommand(
            id="bad",
            argv=["git", "{domain}"],
            placeholders=[
                {"name": "domain", "type": "domain_root"},
                {"name": "domain", "type": "domain_root"},
            ],
            mode="ro",
            completion_basis="provider_outcome",
        )

    with pytest.raises(ValidationError, match="SHELL_METACHARACTER"):
        OperatorCommand(
            id="bad",
            argv=["git", "status", "|", "tee"],
            mode="ro",
            completion_basis="provider_outcome",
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
    }
    assert {
        "OPERATOR_FILE_CLAIMED",
        "OPERATOR_DOMAIN_DIRTY",
        "OPERATOR_ROLLBACK_CONFLICT",
        "OPERATOR_EXTERNAL_ORIGIN",
        "OPERATOR_GRANT_EXCEEDED",
        "OPERATOR_NOT_GRANTED",
        "OPERATOR_ENTRY_EXPIRED",
        "OPERATOR_ENTRY_REVOKED",
    } == OPERATOR_ERROR_CODES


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
        "domain_root",
        "owner",
        "group",
        "site_urls",
        "service",
        "external_log",
    ]
    payload["domain_paths"] = [
        {
            "path": "/",
            "root": True,
            "operations": ["read", "create", "edit", "delete", "exec"],
            "sticky": True,
        }
    ]
    payload["disposable_paths"] = [".cache"]
    payload["git"] = {"baseline": "HEAD", "excludes": [".nutria", ".cache"]}
    payload["commands"] = [
        *payload["commands"],
        {
            "id": "log-helper",
            "argv": ["/usr/local/lib/nutria-operator/log-helper"],
            "mode": "ro",
            "completion_basis": "provider_outcome",
        },
    ]
    payload["smoke_checks"] = [
        {
            "id": "home-status",
            "kind": "url_status",
            "url": "https://example.invalid/",
            "expected_codes": [200, 301, 302],
        },
        {
            "id": "php-fatal",
            "kind": "external_log_tail",
            "path": "/var/log/example-php.log",
            "pattern": "PHP Fatal error",
            "helper_command": "log-helper",
        },
        {
            "id": "php-fpm",
            "kind": "service_active",
            "service": "php-fpm",
        },
    ]
    return payload


def _settings(domain_root: str = "/var/www/wordpress/wp-content/themes/qoe-nutrivip") -> dict:
    return {
        "domain_root": domain_root,
        "owner": "www-data",
        "group": "www-data",
        "site_urls": ["https://nutrivip.es/", "https://nutrivip.es/tienda/"],
        "service": "php8.5-fpm",
        "external_log": "/var/log/php8.5-fpm.log",
    }


def test_settings_slots_bind_every_store_value() -> None:
    bound = bind_operator_profile(_slotted_payload(), _settings())

    assert check_operator_profile(bound) == []
    assert bound.domain_root == "/var/www/wordpress/wp-content/themes/qoe-nutrivip"
    assert bound.onboarding.owner == "www-data"
    assert bound.onboarding.group == "www-data"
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
    external = next(
        item for item in bound.smoke_checks if item.kind == "external_log_tail"
    )
    assert isinstance(external, OperatorExternalLogTailCheck)
    assert external.path == "/var/log/php8.5-fpm.log"


def test_structural_fingerprint_ignores_settings_and_bound_fingerprint_tracks_them() -> None:
    profile = bind_operator_profile(_slotted_payload(), _settings())
    other = bind_operator_profile(
        _slotted_payload(),
        {
            **_settings("/var/www/another/wp-content/themes/other"),
            "owner": "deploy",
            "group": "deploy",
            "site_urls": ["https://example.org/"],
            "service": "php8.4-fpm",
            "external_log": "/var/log/other-php.log",
        },
    )

    assert structural_fingerprint(profile) == structural_fingerprint(other)
    assert profile.structural_fingerprint() == other.structural_fingerprint()
    assert bound_fingerprint(profile) != bound_fingerprint(other)
    assert profile.bound_fingerprint() == bound_fingerprint(profile)
    assert profile.fingerprint() == bound_fingerprint(profile)

    changed = _slotted_payload()
    changed["commands"][0]["argv"].append("--short")
    assert structural_fingerprint(
        bind_operator_profile(changed, _settings())
    ) != structural_fingerprint(profile)


def test_a_profile_without_settings_keeps_the_plain_fingerprint() -> None:
    profile = PluginManifest.from_file(FIXTURE).operator_profiles[0]

    assert structural_fingerprint(profile) == profile.fingerprint()
    assert bound_fingerprint(profile) == profile.fingerprint()


def test_binding_requires_every_declared_slot_and_revalidates_values() -> None:
    with pytest.raises(OperatorProfileBindingError) as missing:
        bind_operator_profile(_slotted_payload(), {"domain_root": "/var/www/site"})
    assert any(
        item == f"{OPERATOR_PROFILE_BINDING_MISSING}:owner"
        for item in missing.value.violations
    )

    with pytest.raises(OperatorProfileBindingError) as invalid:
        bind_operator_profile(
            _slotted_payload(),
            {
                **_settings(),
                "external_log": (
                    "/var/www/wordpress/wp-content/themes/qoe-nutrivip/debug.log"
                ),
            },
        )
    assert any(
        item.startswith(OPERATOR_PROFILE_EXTERNAL_LOG_INSIDE_DOMAIN)
        for item in invalid.value.violations
    )

    with pytest.raises(OperatorProfileBindingError) as traversal:
        bind_operator_profile(_slotted_payload(), {**_settings(), "domain_root": "/var/www/../etc"})
    assert f"{OPERATOR_PROFILE_BINDING_INVALID}:domain_root" in traversal.value.violations


def test_root_marker_resolves_to_the_domain_root_itself() -> None:
    bound = bind_operator_profile(_slotted_payload(), _settings())

    assert bound.domain_paths[0].root is True
    assert bound.domain_paths[0].path == "/"
    assert operator_declared_path(bound.domain_root, bound.domain_paths[0]).as_posix() == (
        bound.domain_root
    )
    with pytest.raises(OperatorPathError) as error:
        operator_declared_path(bound.domain_root, {"path": "/", "root": False})
    assert error.value.code == "OPERATOR_PATH_OUTSIDE_DOMAIN"

    with pytest.raises(ValidationError, match=OPERATOR_PROFILE_ROOT_PATH_INVALID):
        OperatorDomainPath(path="/", operations=["read"])
