"""Accounts: the manifest mode and the per-account runtime contract."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

import nutria_plugin
from nutria_plugin import (
    ACCOUNT_ENVIRONMENTS,
    DEFAULT_ACCOUNT_ENVIRONMENT,
    NUTRIA_ACCOUNT_ENVIRONMENT,
    NUTRIA_ACCOUNT_REF,
    NUTRIA_PLUGIN_STATE_DIR,
    AccountsSpec,
    PluginManifest,
    account_environment,
    account_ref,
    plugin_state_dir,
)

FIXTURE = Path(__file__).parent / "fixtures" / "manifest_0_9_mrw.json"


def _manifest_payload(**overrides) -> dict:
    payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
    payload.update(overrides)
    return payload


@pytest.fixture(autouse=True)
def _clear_runtime_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in (NUTRIA_ACCOUNT_REF, NUTRIA_ACCOUNT_ENVIRONMENT, NUTRIA_PLUGIN_STATE_DIR):
        monkeypatch.delenv(name, raising=False)


def test_accounts_spec_defaults_to_single_account():
    spec = AccountsSpec()

    assert spec.mode == "single"


@pytest.mark.parametrize("mode", ["single", "multiple"])
def test_accounts_spec_accepts_both_modes(mode: str):
    assert AccountsSpec.model_validate({"mode": mode}).mode == mode


def test_accounts_spec_rejects_unknown_mode():
    with pytest.raises(ValidationError, match="mode"):
        AccountsSpec.model_validate({"mode": "many"})


def test_accounts_spec_rejects_extra_fields():
    with pytest.raises(ValidationError, match="Extra inputs"):
        AccountsSpec.model_validate({"mode": "single", "count": 2})


def test_manifest_without_accounts_keeps_todays_behaviour():
    manifest = PluginManifest.model_validate(_manifest_payload())

    assert manifest.accounts is None


@pytest.mark.parametrize("mode", ["single", "multiple"])
def test_manifest_accepts_accounts(mode: str):
    manifest = PluginManifest.model_validate(_manifest_payload(accounts={"mode": mode}))

    assert manifest.accounts is not None
    assert manifest.accounts.mode == mode


def test_manifest_round_trip_omits_absent_accounts():
    manifest = PluginManifest.model_validate(_manifest_payload())

    assert "accounts" not in manifest.model_dump(mode="json", exclude_none=True)


def test_account_ref_is_none_when_unset():
    assert account_ref() is None


def test_account_ref_reads_the_environment(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(NUTRIA_ACCOUNT_REF, "acme-prod-1")

    assert account_ref() == "acme-prod-1"


def test_account_ref_treats_blank_values_as_absent(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(NUTRIA_ACCOUNT_REF, "   ")

    assert account_ref() is None


def test_public_environment_constants_name_the_contract_variables():
    assert NUTRIA_ACCOUNT_REF == "NUTRIA_ACCOUNT_REF"
    assert NUTRIA_ACCOUNT_ENVIRONMENT == "NUTRIA_ACCOUNT_ENVIRONMENT"
    assert NUTRIA_PLUGIN_STATE_DIR == "NUTRIA_PLUGIN_STATE_DIR"
    assert DEFAULT_ACCOUNT_ENVIRONMENT == "production"
    assert ACCOUNT_ENVIRONMENTS == {"production", "sandbox"}


def test_account_environment_defaults_to_production():
    assert account_environment() == "production"


def test_blank_account_environment_means_production(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(NUTRIA_ACCOUNT_ENVIRONMENT, " ")

    assert account_environment() == "production"


@pytest.mark.parametrize("value", ["production", "sandbox", "PRODUCTION", " sandbox "])
def test_account_environment_accepts_the_closed_vocabulary(
    monkeypatch: pytest.MonkeyPatch, value: str
):
    monkeypatch.setenv(NUTRIA_ACCOUNT_ENVIRONMENT, value)

    assert account_environment() in {"production", "sandbox"}


def test_account_environment_rejects_unknown_values(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(NUTRIA_ACCOUNT_ENVIRONMENT, "staging")

    with pytest.raises(ValueError, match="production.*sandbox"):
        account_environment()


def test_plugin_state_dir_uses_the_host_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    host_dir = tmp_path / "account-a" / "state"
    monkeypatch.setenv(NUTRIA_PLUGIN_STATE_DIR, str(host_dir))

    result = plugin_state_dir()

    assert result == host_dir
    assert result.is_dir()


def test_plugin_state_dir_host_directory_wins_over_the_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    host_dir = tmp_path / "host"
    package_like_default = tmp_path / "mcp_server" / ".state"
    monkeypatch.setenv(NUTRIA_PLUGIN_STATE_DIR, str(host_dir))

    result = plugin_state_dir(package_like_default)

    assert result == host_dir
    assert not package_like_default.exists()


def test_plugin_state_dir_uses_the_default_without_the_environment(tmp_path: Path):
    default = tmp_path / "mcp_server" / ".state"

    result = plugin_state_dir(default)

    assert result == default
    assert result.is_dir()


def test_plugin_state_dir_accepts_a_string_default(tmp_path: Path):
    default = tmp_path / "state"

    assert plugin_state_dir(str(default)) == default


def test_plugin_state_dir_keeps_an_existing_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    host_dir = tmp_path / "state"
    host_dir.mkdir()
    marker = host_dir / "ledger.sqlite3"
    marker.write_text("keep", encoding="utf-8")
    monkeypatch.setenv(NUTRIA_PLUGIN_STATE_DIR, str(host_dir))

    assert plugin_state_dir() == host_dir
    assert marker.read_text(encoding="utf-8") == "keep"


def test_plugin_state_dir_requires_a_location():
    with pytest.raises(RuntimeError, match=NUTRIA_PLUGIN_STATE_DIR):
        plugin_state_dir()


def test_plugin_state_dir_never_falls_back_inside_the_installed_package(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
):
    package_state = Path(nutria_plugin.__file__).resolve().parent / ".state"
    host_dir = tmp_path / "host-state"
    monkeypatch.setenv(NUTRIA_PLUGIN_STATE_DIR, str(host_dir))

    result = plugin_state_dir(package_state)

    assert result == host_dir
    assert not result.is_relative_to(package_state.parent)
    assert not package_state.exists()


def test_0_9_manifest_fixture_without_the_new_fields_still_validates():
    manifest = PluginManifest.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))

    assert manifest.accounts is None
    assert manifest.health is None
