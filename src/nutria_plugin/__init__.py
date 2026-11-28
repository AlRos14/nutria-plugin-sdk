"""nutria_plugin — Nutria Plugin SDK

Public API
----------
Models:
    PluginManifest, PluginPaths, PluginScope, PluginRuntimeType, CapabilityDomain

Bundle operations:
    load_plugin_bundle, extract_plugin_bundle, validate_zip

Packaging:
    scaffold_plugin, pack_plugin, validate_plugin_dir, PackagingError

Signing:
    generate_keypair, sign_manifest, verify_manifest, SignatureStatus
"""

import tomllib
from importlib.metadata import PackageNotFoundError, version as _distribution_version
from pathlib import Path

from .capabilities import (
    AUDIENCE_VOCABULARY,
    MAX_ARTIFACT_BYTES,
    PRIVATE_OUTPUT_CLASSES,
    ArtifactSpec,
    CapabilityDescriptor,
    CapabilityEffect,
    CapabilityExposure,
    CapabilityInputBinding,
    CapabilityOutputBinding,
    CapabilityRequirement,
    CompletionBasis,
    CompletionDescriptor,
    DataClass,
    EffectScope,
    IdempotencyDescriptor,
    NonCallableReason,
    PreparedActionDescriptor,
    ResourceBinding,
    ResourceType,
    ResourceTypeDescriptor,
    WorldProjectionDescriptor,
    WorldProviderDescriptor,
)
from .conversation_scope import (
    CONVERSATION_CONTACT,
    apply_conversation_scope,
    offered_to_outside_audience,
    scoped_argument,
)
from .ownership import (
    OWNER_PRIORITY,
    ConversationOwnership,
    OwnerKind,
    ownership_from_event_payload,
)
from .prepared_preview import (
    HOST_CONTROL_RECEIPT_FIELDS,
    PREVIEW_ARTIFACT_CONTENT_FROZEN,
    PREVIEW_CONFORMANCE_VECTORS,
    RECEIPT_CONFORMANCE_VECTORS,
    PluginReceipt,
    ReceiptBindingError,
    assert_host_preserves_receipt,
    assert_receipt_bindings,
    assert_server_receipt_bindings,
    check_prepared_preview,
    check_receipt_bindings,
    host_controlled_tools,
    receipt_field_for_control,
    required_receipt_fields,
)
from .domains import CapabilityDomain, CAPABILITY_DOMAIN_IDS, DOMAIN_LABELS
from .hierarchy import (
    AttributeOperation,
    ChildValue,
    EffectiveAttributeState,
    HierarchicalAttributeDescriptor,
    OperationScope,
    apply_attribute_operation,
)


from .manifest import (
    PluginAdminExtension,
    PluginAdminExtensionKind,
    PluginAdminExtensionPlacement,
    PluginAdminFlow,
    PluginAdminFlowKind,
    PluginAdminFlowPlacement,
    PluginManifest,
    PluginPaths,
    ReviewableActionContract,
    ReviewableActionField,
    ReviewableActionMode,
    PluginRuntimeType,
    PluginScope,
)
from .bundle import PluginBundleError, extract_plugin_bundle, load_plugin_bundle, validate_zip
from .packaging import PackagingError, pack_plugin, scaffold_plugin, validate_plugin_dir
from .signing import SignatureStatus, generate_keypair, sign_manifest, verify_manifest
from .mcp_results import (
    ARTIFACT_OUTPUT_CONFORMANCE_VECTORS,
    MCPResultContractError,
    normalize_mcp_result,
    project_result_path,
    validate_capability_result,
    validate_declared_outputs,
    validate_operation_facts,
)
from .artifacts import (
    ARTIFACT_MALFORMED,
    ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED,
    ARTIFACT_MISSING_CONTENT,
    ARTIFACT_SHA256_MISMATCH,
    ARTIFACT_SIZE_MISMATCH,
    ARTIFACT_TOO_LARGE,
    ArtifactError,
    ArtifactErrorCode,
    ArtifactDescriptor,
    ArtifactFile,
    ArtifactPayload,
    artifact_descriptor,
    artifact_output,
    media_type_accepted,
    read_artifact_argument,
    verify_artifact_output,
)
from .operation_facts import OPERATION_FACTS_KEY, OperationFacts, TargetFact, extract_operation_facts
from .skills import SkillFrontmatter, parse_skill_frontmatter

_FALLBACK_VERSION = "0.9.0"


def _source_checkout_version() -> str | None:
    """Read the adjacent pyproject.toml when this module is imported from a source tree."""
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    if not pyproject.is_file():
        return None
    try:
        project = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("project") or {}
    except (OSError, ValueError, tomllib.TOMLDecodeError):
        return None
    value = str(project.get("version") or "").strip()
    return value or None


def _distribution_version_fallback() -> str:
    try:
        return _distribution_version("nutria-plugin")
    except PackageNotFoundError:
        return _FALLBACK_VERSION


def _resolve_version() -> str:
    # A source checkout is authoritative: an unrelated installed distribution (for example a
    # host venv's older SDK) must not make this tree report a different version.
    return _source_checkout_version() or _distribution_version_fallback()


__version__ = _resolve_version()

__all__ = [
    "__version__",
    # Conversation scope for outside audiences
    "CONVERSATION_CONTACT",
    "apply_conversation_scope",
    "offered_to_outside_audience",
    "scoped_argument",
    # Conversation ownership
    "OWNER_PRIORITY",
    "ConversationOwnership",
    "OwnerKind",
    "ownership_from_event_payload",
    # Manifest
    "PluginManifest",
    "PluginPaths",
    "PluginScope",
    "PluginRuntimeType",
    "CapabilityDomain",
    "CAPABILITY_DOMAIN_IDS",
    "DOMAIN_LABELS",
    "PluginAdminExtension",
    "PluginAdminExtensionKind",
    "PluginAdminExtensionPlacement",
    "PluginAdminFlow",
    "PluginAdminFlowKind",
    "PluginAdminFlowPlacement",
    "ReviewableActionContract",
    "ReviewableActionMode",
    "ReviewableActionField",
    "AUDIENCE_VOCABULARY",
    "MAX_ARTIFACT_BYTES",
    "ArtifactSpec",
    "PRIVATE_OUTPUT_CLASSES",
    "CapabilityDescriptor",
    "CapabilityEffect",
    "CapabilityExposure",
    "CapabilityInputBinding",
    "CapabilityOutputBinding",
    "CapabilityRequirement",
    "CompletionBasis",
    "AttributeOperation",
    "ChildValue",
    "EffectiveAttributeState",
    "HierarchicalAttributeDescriptor",
    "OperationScope",
    "apply_attribute_operation",
    "CompletionDescriptor",
    "DataClass",
    "EffectScope",
    "IdempotencyDescriptor",
    "NonCallableReason",
    "PreparedActionDescriptor",
    "ResourceBinding",
    "ResourceType",
    "ResourceTypeDescriptor",
    "WorldProjectionDescriptor",
    "WorldProviderDescriptor",
    # Bundle
    "PluginBundleError",
    "load_plugin_bundle",
    "extract_plugin_bundle",
    "validate_zip",
    # Packaging
    "PackagingError",
    "scaffold_plugin",
    "pack_plugin",
    "validate_plugin_dir",
    # Signing
    "SignatureStatus",
    "generate_keypair",
    "sign_manifest",
    "verify_manifest",
    # MCP result contracts
    "MCPResultContractError",
    "ARTIFACT_OUTPUT_CONFORMANCE_VECTORS",
    # Prepared-preview conformance
    "PREVIEW_CONFORMANCE_VECTORS",
    "PREVIEW_ARTIFACT_CONTENT_FROZEN",
    "RECEIPT_CONFORMANCE_VECTORS",
    "HOST_CONTROL_RECEIPT_FIELDS",
    "PluginReceipt",
    "ReceiptBindingError",
    "receipt_field_for_control",
    "required_receipt_fields",
    "check_prepared_preview",
    "check_receipt_bindings",
    "assert_receipt_bindings",
    "assert_server_receipt_bindings",
    "host_controlled_tools",
    "assert_host_preserves_receipt",
    "normalize_mcp_result",
    "project_result_path",
    "validate_capability_result",
    "validate_declared_outputs",
    "validate_operation_facts",
    # Artifacts
    "ArtifactDescriptor",
    "ArtifactFile",
    "ArtifactPayload",
    "ArtifactError",
    "ArtifactErrorCode",
    "ARTIFACT_MISSING_CONTENT",
    "ARTIFACT_SHA256_MISMATCH",
    "ARTIFACT_SIZE_MISMATCH",
    "ARTIFACT_TOO_LARGE",
    "ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED",
    "ARTIFACT_MALFORMED",
    "artifact_descriptor",
    "read_artifact_argument",
    "media_type_accepted",
    "artifact_output",
    "verify_artifact_output",
    # Operation facts
    "OPERATION_FACTS_KEY",
    "OperationFacts",
    "TargetFact",
    "extract_operation_facts",
    # Skills
    "SkillFrontmatter",
    "parse_skill_frontmatter",
]
