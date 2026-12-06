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
    OPERATOR_PROFILE_GIT_EXCLUDE_OUTSIDE_DOMAIN,
    OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE,
    OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY,
    OPERATOR_PROFILE_SMOKE_PATH_OUTSIDE_DOMAIN,
    OPERATOR_ROLLBACK_CONFLICT,
    OperatorCommand,
    OperatorCommandError,
    OperatorPathError,
    OperatorProfileError,
    PluginManifest,
    assert_operator_profiles,
    check_operator_profile,
    check_operator_profiles,
    operator_absolute_path,
    operator_path_within,
    render_operator_argv,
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
