"""The plugin authoring guide must keep matching the SDK it documents.

Checked in ``docs/plugin-authoring/**/*.md``, inside inline code and fenced blocks only:

* SDK paths (``src/``, ``docs/``, ``tests/``, ``examples/``) and ``path::symbol`` citations exist;
* classes, functions, constants, snake_case names and dotted manifest fields exist in the SDK, or are
  listed below as names that belong to the Host, a plugin or a vendor;
* ``nutria-plugin`` commands and their flags exist;
* the guide mentions every contract field, enum value and CLI command, its example manifest
  validates, and it states the current package version.

Citations prefixed ``Host:``, ``MRW:`` or ``plugin:`` point outside this repository and are not checked.
"""

from __future__ import annotations

import argparse
import ast
import importlib
import json
import pkgutil
import re
import tomllib
from enum import Enum
from pathlib import Path
from typing import Any, Literal, get_args, get_origin

import pytest
from pydantic import BaseModel

import nutria_plugin
from nutria_plugin import artifacts
from nutria_plugin import (
    capabilities,
    cli,
    health,
    hierarchy,
    manifest,
    operation_facts,
    ownership,
    skills,
)

ROOT = Path(__file__).resolve().parents[1]
GUIDE_DIR = ROOT / "docs" / "plugin-authoring"
GUIDE = GUIDE_DIR / "README.md"
DOCUMENTS = sorted(GUIDE_DIR.rglob("*.md"))

SDK_PATH_ROOTS = ("src/", "docs/", "tests/", "examples/")

# Prefix used in the documents -> model whose fields it names.
FIELD_PREFIXES: dict[str, type[BaseModel]] = {
    "manifest": manifest.PluginManifest,
    "capability": capabilities.CapabilityDescriptor,
    "input": capabilities.CapabilityInputBinding,
    "output": capabilities.CapabilityOutputBinding,
    "completion": capabilities.CompletionDescriptor,
    "provider": capabilities.WorldProviderDescriptor,
    "resource_type": capabilities.ResourceTypeDescriptor,
    "facts": operation_facts.OperationFacts,
    "reviewable_action": manifest.ReviewableActionContract,
    "accounts": manifest.AccountsSpec,
    "health": health.HealthSpec,
}

NESTED_MODELS: tuple[type[BaseModel], ...] = (
    capabilities.ArtifactSpec,
    artifacts.ArtifactFile,
    artifacts.ArtifactDescriptor,
    artifacts.ArtifactPayload,
    capabilities.CapabilityRequirement,
    capabilities.PreparedActionDescriptor,
    capabilities.IdempotencyDescriptor,
    capabilities.CompletionDescriptor,
    capabilities.NonCallableReason,
    capabilities.ResourceBinding,
    health.ConnectionHealth,
    hierarchy.HierarchicalAttributeDescriptor,
    operation_facts.TargetFact,
    operation_facts.ProviderUsageFact,
    manifest.TaskTypeDescriptor,
    manifest.TaskTypeCoverage,
    manifest.RoutineDescriptor,
    manifest.RoutineSchedule,
    skills.SkillFrontmatter,
)

ENUMS: tuple[type[Enum], ...] = (
    capabilities.CapabilityEffect,
    capabilities.EffectScope,
    capabilities.DataClass,
    capabilities.CapabilityExposure,
    capabilities.RecommendedPermission,
    manifest.PluginRuntimeType,
    manifest.PluginScope,
    manifest.ReviewableActionField,
    manifest.ReviewableActionMode,
    manifest.PluginAdminExtensionKind,
    manifest.PluginAdminExtensionPlacement,
    manifest.PluginAdminFlowKind,
    manifest.PluginAdminFlowPlacement,
    nutria_plugin.CapabilityDomain,
    nutria_plugin.OperationScope,
    ownership.OwnerKind,
)

LITERALS: tuple[Any, ...] = (
    artifacts.ArtifactErrorCode,
    capabilities.CompletionBasis,
    health.ConnectionHealthState,
    manifest.AccountMode,
    manifest.RecommendedPower,
    manifest.RoutineCadence,
    manifest.RoutineWeekday,
    operation_facts.ProviderOutcome,
    operation_facts.MutationFact,
    operation_facts.VerificationFact,
    operation_facts.TargetOutcome,
    operation_facts.OperationPhase,
    operation_facts.ProviderUsageCostBasis,
)

# Names cited by the documents that are NOT part of the SDK. Add a name here only after checking that
# it really belongs elsewhere; never to silence a removed SDK name.
EXTERNAL_NAMES = frozenset(
    """
    PreparedPreviewContractError SkillConnection ReceiptClassifier ToolError FastMCP TransmEnvio
    NutriaWC base_url reconcile_only send_message ValueError
    PREPARED_ACTION_ALREADY_CONSUMED PREVIEW_SCHEMA_CHANGED DECLARED_COMPLETION_NOT_PROVEN
    NUTRIA_PLUGIN_SETTINGS_JSON NUTRIA_PLUGIN_LOG_DIR NUTRIA_EVENT_WEBHOOK_SECRET
    ACME_API_KEY SMTP_HOST SMTP_PORT SMTP_USER SMTP_PASSWORD
    TRELLO_API_KEY TRELLO_TOKEN WC_MCP WORDPRESS_URL WORDPRESS_APP_USER WORDPRESS_APP_PASSWORD
    NUTRIA_WP_WC_KEY NUTRIA_WP_WC_SECRET
    CORREOS_IDENTITY_CLIENT_ID CORREOS_IDENTITY_CLIENT_SECRET CORREOS_CLIENT_ID
    CORREOS_CLIENT_SECRET CORREOS_TRACKPUB_CLIENT_ID CORREOS_TRACKPUB_CLIENT_SECRET
    """.split()
    + """
    content_base64 allowed_connections api_key build_odoo_plugins classify_receipt classify_email client_id
    client_secret confirm_shipment create_and_confirm_shipment create_note create_shipment
    custom_header customer_entity_selector dedupe_key contact_id conversation_id conversation_ownership
    env_var event_ts event_type execute_kw expected_normalization_state_fingerprint
    expected_normalized_effect_fingerprint external_auth external_channel_wakeups fields_get
    find_shipments get_label get_order_info get_shipping_tracking input_schema inspect_gateway_operation
    list_id list_recent_orders list_tools normalize_shipment_request nutralia_numbers
    nutralia_webhook_bridge odoo_middleware owner_kind parse_connection_tool_name preview_only
    idempotency_key prepare_customer_message reconcile_gateway_operation result_mapping
    search_read send_customer_message send_email send_notification_email send_resolved_email_reply
    shipping_shipment_delivery source_ref stock_lot_delivery_filter store_name terminal_states
    timeout_seconds poll_interval_ms update_order_status woo_mcp _cancellation_receipt
    _claim_idempotency _create_shipment_result _gateway_request _inject_audit_context
    _shipment_execution_arguments _soap_call_sagec
    """.split()
)

_FENCE = re.compile(r"^[ \t]*```[^\n]*\n(.*?)^[ \t]*```[ \t]*$", re.MULTILINE | re.DOTALL)
_PYTHON_FENCE = re.compile(r"^```python\n(.*?)^```", re.MULTILINE | re.DOTALL)
_SPAN = re.compile(r"`([^`\n]+)`")
_PATH = re.compile(r"^(?P<path>[^\s:]+?)(?:::(?P<symbol>[A-Za-z_][\w.]*)|:\d+(?:-\d+)?)?$")
_DOTTED_MODULE = re.compile(r"^nutria_plugin(?:\.\w+)+$")
_CLASS = re.compile(
    r"^(?=(?:[A-Za-z0-9]*?[A-Z]){2})(?=[A-Za-z0-9]*[a-z])[A-Z][A-Za-z0-9]*(?:\.[a-z_]\w*)?$"
)
_CALL = re.compile(r"^([A-Za-z_]\w*)\(.*\)$")
_CONSTANT = re.compile(r"^[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+$")
_SNAKE = re.compile(r"^_?[a-z][a-z0-9]*(?:_[a-z0-9]+)+$")
_FIELD = re.compile(rf"^({'|'.join(FIELD_PREFIXES)})((?:\.[a-z_]+)+)$")
_COMMAND = re.compile(r"(?<![\w/-])nutria-plugin[ \t]+([a-z][a-z-]*)(.*)")


def _sdk_modules() -> list[Any]:
    names = [info.name for info in pkgutil.iter_modules(nutria_plugin.__path__)]
    return [nutria_plugin] + [importlib.import_module(f"nutria_plugin.{name}") for name in names]


def _literal_values(annotation: Any) -> set[str]:
    if get_origin(annotation) is Literal:
        return {str(value) for value in get_args(annotation)}
    return {value for argument in get_args(annotation) for value in _literal_values(argument)}


def _sdk_names() -> set[str]:
    """Every name the SDK defines: attributes, string constants, fields, literal and enum values."""
    found: set[str] = set(nutria_plugin.AUDIENCE_VOCABULARY)
    for module in _sdk_modules():
        found.add(module.__name__.rsplit(".", 1)[-1])
        for name, value in vars(module).items():
            found.add(name)
            if isinstance(value, str) and name.isupper():
                found.add(value)
            if isinstance(value, type) and issubclass(value, BaseModel):
                found.update(value.model_fields)
                found.update(vars(value))
                for field in value.model_fields.values():
                    found.update(_literal_values(field.annotation))
            if isinstance(value, type) and issubclass(value, Enum):
                found.update(str(member.value) for member in value)
    for literal in LITERALS:
        found.update(get_args(literal))
    return found


SDK_NAMES = _sdk_names()


def _sdk_attribute(name: str) -> Any:
    for module in _sdk_modules():
        if hasattr(module, name):
            return getattr(module, name)
    return None


def _models_in(annotation: Any) -> list[type[BaseModel]]:
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return [annotation]
    return [model for argument in get_args(annotation) for model in _models_in(argument)]


def _field_exists(model: type[BaseModel], parts: list[str]) -> bool:
    head, *rest = parts
    if head not in model.model_fields:
        return False
    if not rest:
        return True
    return any(
        _field_exists(nested, rest) for nested in _models_in(model.model_fields[head].annotation)
    )


def _defines(path: Path, symbol: str) -> bool:
    body: list[ast.stmt] = ast.parse(path.read_text(encoding="utf-8")).body
    for part in symbol.split("."):
        for node in body:
            names: list[str] = []
            if isinstance(node, ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef):
                names = [node.name]
            elif isinstance(node, ast.Assign):
                names = [t.id for t in node.targets if isinstance(t, ast.Name)]
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                names = [node.target.id]
            if part in names:
                body = getattr(node, "body", [])
                break
        else:
            return False
    return True


def _cli_parser() -> dict[str, set[str]]:
    """``{command: option strings}`` read from the real argparse definition."""
    captured: list[argparse.ArgumentParser] = []

    class _Captured(Exception):
        pass

    def _capture(self: argparse.ArgumentParser, *_args: Any, **_kwargs: Any) -> None:
        captured.append(self)
        raise _Captured

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(argparse.ArgumentParser, "parse_args", _capture)
        with pytest.raises(_Captured):
            cli.main([])
    subparsers = next(
        action for action in captured[0]._actions if isinstance(action, argparse._SubParsersAction)
    )
    return {
        name: {option for action in sub._actions for option in action.option_strings}
        for name, sub in subparsers.choices.items()
    }


CLI = _cli_parser()


def check_span(span: str) -> str | None:
    """Why one inline code span cites something that does not exist, or ``None``."""
    span = span.strip()
    if span.startswith(SDK_PATH_ROOTS) and (match := _PATH.match(span)):
        path = match["path"]
        if any(mark in path for mark in "<>*…"):
            return None
        target = ROOT / path
        if not target.exists():
            return f"path does not exist: {path}"
        if match["symbol"] and not _defines(target, match["symbol"]):
            return f"{path} does not define {match['symbol']}"
        return None
    if _DOTTED_MODULE.match(span):
        try:
            pkgutil.resolve_name(span)
        except (ImportError, AttributeError):
            return f"not importable: {span}"
        return None
    if field := _FIELD.match(span):
        model = FIELD_PREFIXES[field[1]]
        if not _field_exists(model, field[2].lstrip(".").split(".")):
            return f"{model.__name__} has no field {span}"
        return None
    if call := _CALL.match(span):
        name = call[1]
        if name in EXTERNAL_NAMES or _sdk_attribute(name) is not None or name == "Field":
            return None
        return f"unknown function or class: {name}"
    if _CLASS.match(span):
        name, _, attribute = span.partition(".")
        if name in EXTERNAL_NAMES:
            return None
        value = _sdk_attribute(name)
        if value is None:
            return f"unknown class: {name}"
        if attribute and not (
            hasattr(value, attribute) or attribute in getattr(value, "model_fields", {})
        ):
            return f"{name} has no attribute {attribute}"
        return None
    if _CONSTANT.match(span) or _SNAKE.match(span):
        if span in SDK_NAMES or span in EXTERNAL_NAMES:
            return None
        return f"unknown name: {span}"
    return None


def check_commands(code: str) -> list[str]:
    """Violations for every ``nutria-plugin <command> [flags]`` in one piece of code."""
    problems: list[str] = []
    for line in code.replace("\\\n", " ").splitlines():
        for match in _COMMAND.finditer(line):
            command, rest = match[1], match[2].split("#", 1)[0]
            if command not in CLI:
                problems.append(f"unknown CLI command: nutria-plugin {command}")
                continue
            for flag in re.findall(r"(?<!\S)(--?[A-Za-z][\w-]*)", rest):
                if flag not in CLI[command]:
                    problems.append(f"nutria-plugin {command} has no flag {flag}")
    return problems


def check_document(text: str) -> list[str]:
    fenced = _FENCE.findall(text)
    spans = _SPAN.findall(_FENCE.sub("", text))
    problems = [problem for span in spans if (problem := check_span(span))]
    for code in [*fenced, *spans]:
        problems += check_commands(code)
    for block in _PYTHON_FENCE.findall(text):
        for node in ast.walk(ast.parse(block)):
            if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("nutria_plugin"):
                module = importlib.import_module(node.module)
                problems += [
                    f"{node.module} does not export {alias.name}"
                    for alias in node.names
                    if not hasattr(module, alias.name)
                ]
    return problems


def _guide_code() -> str:
    """Everything the guide writes as code (inline or fenced)."""
    text = GUIDE.read_text(encoding="utf-8")
    return "\n".join([*_FENCE.findall(text), *_SPAN.findall(_FENCE.sub("", text))])


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda p: str(p.relative_to(GUIDE_DIR)))
def test_citations_exist_in_the_sdk(document: Path) -> None:
    assert check_document(document.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("document", DOCUMENTS, ids=lambda p: str(p.relative_to(GUIDE_DIR)))
def test_relative_links_resolve(document: Path) -> None:
    links = re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", document.read_text(encoding="utf-8"))
    broken = [link for link in links if "://" not in link and not (document.parent / link).exists()]

    assert broken == []


def test_expected_documents_are_present() -> None:
    names = {str(path.relative_to(GUIDE_DIR)) for path in DOCUMENTS}

    assert {"README.md", "plugins-inventory.md"} <= names
    assert any(name.startswith("briefs/") for name in names)


def test_guide_was_verified_against_this_version() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    stated = re.findall(
        r"\*\*Last verified against SDK ([0-9][\w.+-]*?)\*\*", GUIDE.read_text(encoding="utf-8")
    )

    assert stated == [project["version"]], (
        "Re-verify docs/plugin-authoring against the changes of this release, "
        "then update its 'Last verified against SDK' line."
    )


@pytest.mark.parametrize("prefix", [p for p in FIELD_PREFIXES if p != "completion"])
def test_guide_names_every_contract_field(prefix: str) -> None:
    text = GUIDE.read_text(encoding="utf-8")
    missing = [
        f"{prefix}.{name}"
        for name in FIELD_PREFIXES[prefix].model_fields
        if f"`{prefix}.{name}`" not in text
    ]

    assert missing == []


def test_guide_names_every_nested_field_enum_value_and_audience() -> None:
    expected: set[str] = set(nutria_plugin.AUDIENCE_VOCABULARY)
    for model in NESTED_MODELS:
        expected.update(model.model_fields)
    for enum in ENUMS:
        expected.update(str(member.value) for member in enum)
    for literal in LITERALS:
        expected.update(get_args(literal))

    code = _guide_code()
    missing = [word for word in expected if not re.search(rf"(?<!\w){re.escape(word)}(?!\w)", code)]

    assert sorted(missing) == []


def test_guide_documents_every_cli_command() -> None:
    text = GUIDE.read_text(encoding="utf-8")

    assert [name for name in CLI if f"nutria-plugin {name}" not in text] == []


def test_guide_example_manifests_validate() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    blocks = re.findall(r"<!-- validate: manifest -->\n```json\n(.*?)^```", text, re.M | re.S)

    assert blocks
    for block in blocks:
        nutria_plugin.PluginManifest.model_validate(json.loads(block))


@pytest.mark.parametrize(
    "document",
    [
        "`src/nutria_plugin/removed_module.py`",
        "`src/nutria_plugin/manifest.py::RemovedClass`",
        "`nutria_plugin.removed_module`",
        "`RemovedContract`",
        "`PluginManifest.removed_attribute`",
        "`removed_helper(capability)`",
        "`removed_helper_name`",
        "`REMOVED_VECTORS_CONSTANT`",
        "`manifest.compatibility`",
        "`capability.completion.removed`",
        "`nutria-plugin publish`",
        "```bash\nuv run nutria-plugin pack . \\\n  --removed-flag\n```",
        "```python\nfrom nutria_plugin import RemovedContract\n```",
    ],
)
def test_the_checker_detects_drift(document: str) -> None:
    assert check_document(document)


def test_the_checker_accepts_real_and_external_citations() -> None:
    document = (
        "`src/nutria_plugin/manifest.py::PluginManifest` `capability.completion.basis` "
        "`nutria_plugin.hierarchy` `check_prepared_preview` `Host:src/anything.py` "
        "`nutria-plugin pack . --output x.zip`"
    )

    assert check_document(document) == []
