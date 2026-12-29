"""
Plugin manifest models for Nutria plugins.

These models are the canonical schema for plugin.json and are shared between
the SDK (for plugin authors) and the ChatBotNutralia runtime (for validation
at install time).
"""

from __future__ import annotations

import json
import hashlib
import re
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_serializer, model_validator

from .capabilities import (
    CapabilityDescriptor,
    CapabilityEffect,
    CapabilityExposure,
    RecommendedPermission,
    ResourceType,
    WorldProviderDescriptor,
    _is_artifact_type,
)
from .health import HealthSpec
from .operator import OperatorProfile, check_operator_profiles

_SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\."
    r"(0|[1-9]\d*)\."
    r"(0|[1-9]\d*)"
    r"(?:-[0-9A-Za-z.-]+)?"
    r"(?:\+[0-9A-Za-z.-]+)?$"
)


def _enum_value(value: Any) -> str:
    """Normalize enum members and JSON strings for cross-version Pydantic output."""
    return str(value.value if isinstance(value, Enum) else value)


def _validate_relative_path(value: str) -> str:
    path = PurePosixPath(value)
    if path.is_absolute():
        raise ValueError("plugin component paths must be relative")
    if any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("plugin component paths cannot contain empty, '.' or '..' segments")
    return path.as_posix()


class PluginRuntimeType(str, Enum):
    """Runtime modes Nutria can use to expose plugin tools."""

    REMOTE_MCP = "remote_mcp"
    DECLARATIVE_API = "declarative_api"
    OPENAPI_BRIDGE = "openapi_bridge"
    SOAP_BRIDGE = "soap_bridge"


class PluginScope(str, Enum):
    """Scope where a plugin is installed."""

    PLATFORM = "platform"
    STORE = "store"
    PERSONA = "persona"


class ReviewableActionMode(str, Enum):
    """How a host-owned reviewable action addresses a channel resource."""

    NEW = "new"
    REPLY = "reply"


# The semantic vocabulary is deliberately small.  A plugin maps these stable
# names to its own MCP/API argument names; it must not invent a second host
# draft vocabulary.
class ReviewableActionField(str, Enum):
    """Stable host fields which may be mapped into a delivery tool."""

    RECIPIENT = "recipient"
    BODY = "body"
    SUBJECT = "subject"
    HTML_BODY = "html_body"
    REPLY_TARGET = "reply_target"
    SOURCE_REF = "source_ref"
    ORDER_ID = "order_id"
    AUDIT_CONTEXT = "audit_context"
    IDEMPOTENCY_KEY = "idempotency_key"
    SOURCE_FINGERPRINT = "source_fingerprint"
    THREAD_ID = "thread_id"
    CHANNEL = "channel"
    MODE = "mode"
    #: World artifact references attached to the Host's draft. The mapped execution argument must be a
    #: list-valued artifact input (``many: true`` with an ``artifact`` specification).
    ATTACHMENTS = "attachments"


class ReviewableActionContract(BaseModel):
    """Contract between ChatBotNutralia's draft store and a plugin delivery tool."""

    id: str = Field(..., pattern=r"^[a-z][a-z0-9\-]{0,63}$")
    kind: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_\-]*$")
    channel: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_\-]*$")
    modes: List[ReviewableActionMode] = Field(..., min_length=1)
    connection_id: str = Field(..., pattern=r"^[a-zA-Z][a-zA-Z0-9_\-]{0,127}$")
    execute_capability: str = Field(..., pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    prepare_capability: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    argument_map: Dict[ReviewableActionField, str]
    required_fields: List[ReviewableActionField] = Field(
        default_factory=lambda: [
            ReviewableActionField.RECIPIENT,
            ReviewableActionField.BODY,
        ]
    )
    editable_fields: List[ReviewableActionField] = Field(default_factory=list)
    immutable_fields: List[ReviewableActionField] = Field(
        default_factory=lambda: [
            ReviewableActionField.RECIPIENT,
            ReviewableActionField.SOURCE_REF,
            ReviewableActionField.REPLY_TARGET,
            ReviewableActionField.CHANNEL,
            ReviewableActionField.MODE,
        ]
    )

    model_config = {"extra": "forbid", "use_enum_values": True}

    @field_validator("required_fields", "editable_fields", "immutable_fields")
    @classmethod
    def _dedupe_enums(cls, value: List[Any]) -> List[Any]:
        result: List[Any] = []
        for item in value:
            if item not in result:
                result.append(item)
        return result

    @field_validator("argument_map")
    @classmethod
    def _validate_argument_map(
        cls, value: Dict[ReviewableActionField, str]
    ) -> Dict[ReviewableActionField, str]:
        if not value:
            raise ValueError("argument_map cannot be empty")
        targets: set[str] = set()
        for semantic, target in value.items():
            target = str(target).strip()
            if not re.fullmatch(r"^[a-zA-Z][a-zA-Z0-9_\-]{0,127}$", target):
                raise ValueError(f"unsafe plugin argument mapping for {semantic}: {target!r}")
            if target in targets:
                raise ValueError("argument_map cannot map multiple semantic fields to one argument")
            targets.add(target)
            value[semantic] = target
        return value

    @model_validator(mode="after")
    def _validate_contract(self) -> "ReviewableActionContract":
        if len(self.modes) != len(set(self.modes)):
            raise ValueError("modes must not contain duplicates")
        required = {_enum_value(field) for field in self.required_fields}
        mapped = {_enum_value(field) for field in self.argument_map}
        missing = required - mapped
        if missing:
            raise ValueError(
                "argument_map is missing required semantic fields: " + ", ".join(sorted(missing))
            )
        required_baseline = {
            ReviewableActionField.RECIPIENT.value,
            ReviewableActionField.BODY.value,
        }
        if not required_baseline.issubset(required):
            raise ValueError("required_fields must include recipient and body")
        # Every external delivery must be replay-safe.  The host always sends
        # the immutable action ID through this semantic field, so omitting it
        # would make an otherwise valid contract unsafe to execute.
        if ReviewableActionField.IDEMPOTENCY_KEY.value not in mapped:
            raise ValueError("argument_map must include idempotency_key")
        editable = {_enum_value(field) for field in self.editable_fields}
        immutable = {_enum_value(field) for field in self.immutable_fields}
        mandatory_immutable = {
            ReviewableActionField.RECIPIENT.value,
            ReviewableActionField.SOURCE_REF.value,
            ReviewableActionField.SOURCE_FINGERPRINT.value,
            ReviewableActionField.REPLY_TARGET.value,
            ReviewableActionField.THREAD_ID.value,
            ReviewableActionField.ORDER_ID.value,
            ReviewableActionField.CHANNEL.value,
            ReviewableActionField.MODE.value,
        }
        overlap = editable & (immutable | mandatory_immutable)
        if overlap:
            overlap_text = ", ".join(sorted(overlap))
            raise ValueError(f"fields cannot be both editable and immutable: {overlap_text}")
        if not editable.issubset(mapped):
            missing_editable = editable - mapped
            raise ValueError(
                "editable_fields must be present in argument_map: "
                + ", ".join(sorted(missing_editable))
            )
        if self.prepare_capability and self.prepare_capability == self.execute_capability:
            raise ValueError("preparation and execution capabilities must be different")
        return self

    def fingerprint(self) -> str:
        """Return a stable fingerprint used by the host for send-time checks."""
        payload = self.model_dump(mode="json", exclude_none=True)
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


class PluginPaths(BaseModel):
    """Relative paths used inside the plugin ZIP."""

    connections_dir: str = "connections"
    skills_dir: str = "skills"
    context_docs_dir: str = "context_docs"
    settings_schema: str = "settings.schema.json"
    hooks_file: str = "hooks/hooks.json"
    specs_dir: str = "specs"
    assets_dir: str = "assets"
    mcp_server_dir: str = "mcp_server"

    @field_validator(
        "connections_dir",
        "skills_dir",
        "context_docs_dir",
        "settings_schema",
        "hooks_file",
        "specs_dir",
        "assets_dir",
        "mcp_server_dir",
    )
    @classmethod
    def _validate_paths(cls, value: str) -> str:
        return _validate_relative_path(value)


class PluginAdminExtensionPlacement(str, Enum):
    """Admin UI locations where a plugin can mount host-rendered extensions."""

    PLUGINS_DETAIL = "plugins.detail"


class PluginAdminExtensionKind(str, Enum):
    """Host-rendered extension types supported by the admin frontend."""

    TABLE = "table"


class PluginAdminExtension(BaseModel):
    """Declarative admin/frontend extension exposed by a plugin."""

    id: str = Field(..., pattern=r"^[a-z][a-z0-9\-]*$", max_length=64)
    title: str = Field(..., min_length=1, max_length=128)
    description: Optional[str] = Field(default=None, max_length=512)
    placement: PluginAdminExtensionPlacement = PluginAdminExtensionPlacement.PLUGINS_DETAIL
    kind: PluginAdminExtensionKind = PluginAdminExtensionKind.TABLE
    schema_path: str

    @field_validator("schema_path")
    @classmethod
    def _validate_schema_path(cls, value: str) -> str:
        path = _validate_relative_path(value)
        if not path.lower().endswith(".json"):
            raise ValueError("admin extension schema_path must point to a JSON file")
        return path


class PluginAdminFlowPlacement(str, Enum):
    """Admin UI locations where a plugin can mount host-rendered flows."""

    PLUGINS_DETAIL = "plugins.detail"


class PluginAdminFlowKind(str, Enum):
    """Host-rendered operator flow types supported by the admin frontend."""

    EXTERNAL_AUTH = "external_auth"
    OPERATOR_SETUP = "operator_setup"


class PluginAdminFlow(BaseModel):
    """Declarative admin/operator flow exposed by a plugin."""

    id: str = Field(..., pattern=r"^[a-z][a-z0-9\-]*$", max_length=64)
    title: str = Field(..., min_length=1, max_length=128)
    description: Optional[str] = Field(default=None, max_length=512)
    placement: PluginAdminFlowPlacement = PluginAdminFlowPlacement.PLUGINS_DETAIL
    kind: PluginAdminFlowKind = PluginAdminFlowKind.EXTERNAL_AUTH
    schema_path: str

    @field_validator("schema_path")
    @classmethod
    def _validate_schema_path(cls, value: str) -> str:
        path = _validate_relative_path(value)
        if not path.lower().endswith(".json"):
            raise ValueError("admin flow schema_path must point to a JSON file")
        return path


AccountMode = Literal["single", "multiple"]


class AccountsSpec(BaseModel):
    """How many provider accounts one plugin installation serves.

    The Host starts one plugin process per account either way; ``multiple`` only tells it that the
    installation may hold several accounts. ``single`` keeps the behaviour of older manifests.
    """

    mode: AccountMode = "single"

    model_config = {"extra": "forbid"}


RecommendedPower = Literal["habitual", "alta", "maxima"]

RoutineCadence = Literal["daily", "weekly", "monthly"]
RoutineWeekday = Literal[
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def _validate_localized_label(value: Dict[str, str], kind: str) -> Dict[str, str]:
    if "es" not in value and "en" not in value:
        raise ValueError(f"{kind} label must include 'es' or 'en'")
    for locale, text in value.items():
        if not locale.strip():
            raise ValueError(f"{kind} label locale keys must not be empty")
        if not 1 <= len(text) <= 80:
            raise ValueError(f"{kind} label {locale!r} must be 1..80 characters")
    return value


class TaskTypeCoverage(BaseModel):
    """Capabilities and guides (skills) covered by one task type."""

    capabilities: List[str] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)

    model_config = {"extra": "forbid"}

    @field_validator("capabilities")
    @classmethod
    def _validate_capabilities(cls, value: List[str]) -> List[str]:
        seen: set[str] = set()
        for capability_id in value:
            if not re.fullmatch(r"^[a-z][a-z0-9_.-]{0,127}$", capability_id):
                raise ValueError(
                    f"task type coverage capability {capability_id!r} must be a "
                    "stable lowercase capability id"
                )
            if capability_id in seen:
                raise ValueError(
                    f"capability {capability_id!r} is listed more than once in task type coverage"
                )
            seen.add(capability_id)
        return value

    @field_validator("skills")
    @classmethod
    def _validate_skills(cls, value: List[str]) -> List[str]:
        seen: set[str] = set()
        for skill_name in value:
            if not re.fullmatch(r"^[a-z][a-z0-9-]{0,63}$", skill_name):
                raise ValueError(
                    f"task type coverage skill {skill_name!r} must be a lowercase skill name"
                )
            if skill_name in seen:
                raise ValueError(
                    f"skill {skill_name!r} is listed more than once in task type coverage"
                )
            seen.add(skill_name)
        return value

    @model_validator(mode="after")
    def _validate_non_empty(self) -> "TaskTypeCoverage":
        if not self.capabilities and not self.skills:
            raise ValueError("task type covers must list at least one capability or skill")
        return self

    @model_serializer(mode="wrap")
    def _serialize(self, handler, info):
        data = handler(self)
        # A manifest with only covered capabilities (the 0.15.0 shape) must not gain an
        # empty ``skills`` key in dumps used for signing, so its canonical payload stays
        # byte-identical. Plain dumps keep the default empty list.
        if not self.skills and (info.exclude_none or info.exclude_defaults):
            data.pop("skills", None)
        return data


class TaskTypeDescriptor(BaseModel):
    """A kind of work a plugin declares, with its recommended power tier.

    The plugin only suggests a tier; central approves it and the client chooses. Reading a
    task type never authorizes a charge.
    """

    id: str = Field(
        ...,
        pattern=r"^[a-z][a-z0-9_]{0,63}\.[a-z][a-z0-9_]{0,63}$",
        description=(
            "Fully qualified <plugin_id with '-' replaced by '_'>.<slug>; "
            "the slug matches [a-z][a-z0-9_]{0,63}."
        ),
    )
    label: Dict[str, str] = Field(..., min_length=1)
    description: str = Field(..., min_length=1, max_length=500)
    recommended_power: RecommendedPower
    covers: TaskTypeCoverage

    model_config = {"extra": "forbid"}

    @field_validator("label")
    @classmethod
    def _validate_label(cls, value: Dict[str, str]) -> Dict[str, str]:
        return _validate_localized_label(value, "task type")


class RoutineSchedule(BaseModel):
    """When a routine runs, in the brand's local time."""

    cadence: RoutineCadence
    time: str = Field(
        ...,
        pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$",
        description="24-hour HH:MM in the brand's local time.",
    )
    weekday: RoutineWeekday | None = None
    day_of_month: int | None = Field(default=None, strict=True, ge=1, le=28)

    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def _validate_schedule(self) -> "RoutineSchedule":
        if self.cadence == "weekly":
            if self.weekday is None:
                raise ValueError("weekly schedule requires weekday")
        elif self.weekday is not None:
            raise ValueError("weekday is only allowed when cadence is 'weekly'")
        if self.cadence == "monthly":
            if self.day_of_month is None:
                raise ValueError("monthly schedule requires day_of_month")
        elif self.day_of_month is not None:
            raise ValueError("day_of_month is only allowed when cadence is 'monthly'")
        return self


class RoutineDescriptor(BaseModel):
    """Recurring work born in one of the plugin's task types.

    The brand enables routines in its panel and the Host creates the task at the scheduled
    time with ``objective`` as its objective text.
    """

    id: str = Field(
        ...,
        pattern=r"^[a-z][a-z0-9_]{0,63}\.[a-z][a-z0-9_]{0,63}$",
        description=(
            "Fully qualified <plugin_id with '-' replaced by '_'>.<slug>; "
            "the slug matches [a-z][a-z0-9_]{0,63}."
        ),
    )
    task_type: str = Field(
        ...,
        pattern=r"^[a-z][a-z0-9_]{0,63}\.[a-z][a-z0-9_]{0,63}$",
    )
    label: Dict[str, str] = Field(..., min_length=1)
    description: str = Field(..., min_length=1, max_length=500)
    objective: str = Field(..., min_length=1, max_length=1000)
    default_schedule: RoutineSchedule
    default_enabled: bool = Field(default=False, strict=True)

    model_config = {"extra": "forbid"}

    @field_validator("label")
    @classmethod
    def _validate_label(cls, value: Dict[str, str]) -> Dict[str, str]:
        return _validate_localized_label(value, "routine")


class PluginManifest(BaseModel):
    """Manifest stored in plugin.json — the single source of truth for plugin metadata."""

    schema_version: Literal["6.0"]
    id: str = Field(..., pattern=r"^[a-z][a-z0-9\-]*$", max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    version: str = Field(..., min_length=5, max_length=64)
    description: str = Field(..., min_length=1, max_length=1024)
    author: str = Field(..., min_length=1, max_length=128)
    runtime_types: List[PluginRuntimeType] = Field(default_factory=list, min_length=1)
    default_scope: PluginScope = PluginScope.STORE
    accounts: AccountsSpec | None = None
    health: HealthSpec | None = None
    paths: PluginPaths = Field(default_factory=PluginPaths)
    required_secrets: List[str] = Field(default_factory=list)
    optional_secrets: List[str] = Field(default_factory=list)
    remote_endpoints: List[str] = Field(default_factory=list)
    capabilities: List[CapabilityDescriptor] = Field(..., min_length=1)
    world_providers: List[WorldProviderDescriptor] = Field(..., min_length=1)
    tags: List[str] = Field(default_factory=list)
    #: Optional kinds of work this plugin declares, so a client can pick a power tier per
    #: task type. ``None`` (the default) is not stated; dumps excluding ``None`` values
    #: omit it, so older manifests serialize and sign identically.
    task_types: List[TaskTypeDescriptor] | None = None
    #: Optional recurring work born in one of this plugin's task types. ``None`` (the
    #: default) is not stated; dumps excluding ``None`` values omit it like task_types.
    routines: List[RoutineDescriptor] | None = None
    reviewable_actions: List[ReviewableActionContract] = Field(default_factory=list)
    operator_profiles: List[OperatorProfile] = Field(default_factory=list)
    admin_extensions: List[PluginAdminExtension] = Field(default_factory=list)
    admin_flows: List[PluginAdminFlow] = Field(default_factory=list)
    mcp_server_entry: Optional[str] = None  # e.g. "server.py" inside mcp_server_dir
    homepage: Optional[str] = None
    license: Optional[str] = None
    signature: Optional[str] = None  # hex-encoded ECDSA-P256 DER signature

    model_config = {"extra": "forbid"}

    @field_validator("version")
    @classmethod
    def _validate_version(cls, value: str) -> str:
        if not _SEMVER_RE.match(value):
            raise ValueError("plugin version must use semantic versioning")
        return value

    @field_validator("required_secrets", "optional_secrets", "tags")
    @classmethod
    def _dedupe_string_lists(cls, value: List[str]) -> List[str]:
        cleaned: List[str] = []
        for item in value:
            item = item.strip()
            if item and item not in cleaned:
                cleaned.append(item)
        return cleaned

    @model_validator(mode="after")
    def _validate_capability_references(self) -> "PluginManifest":
        capability_ids = [capability.id for capability in self.capabilities]
        if len(capability_ids) != len(set(capability_ids)):
            raise ValueError("capabilities must not contain duplicate IDs")
        action_ids_list = [action.id for action in self.reviewable_actions]
        if len(action_ids_list) != len(set(action_ids_list)):
            raise ValueError("reviewable_actions must not contain duplicate contract IDs")
        capability_map = {capability.id: capability for capability in self.capabilities}
        provider_ids = [provider.id for provider in self.world_providers]
        if len(provider_ids) != len(set(provider_ids)):
            raise ValueError("world_providers must not contain duplicate IDs")
        provider_connections = {
            provider.connection_id for provider in self.world_providers if provider.connection_id
        }
        missing_provider_connections = {
            capability.connection_id
            for capability in self.capabilities
            if capability.connection_id and capability.connection_id not in provider_connections
        }
        if missing_provider_connections:
            raise ValueError(
                "capability connections require a matching world provider: "
                + ", ".join(sorted(missing_provider_connections))
            )
        provider_resource_types = {
            provider.connection_id: {
                resource.id.value if isinstance(resource.id, ResourceType) else str(resource.id)
                for resource in provider.resource_types
            }
            for provider in self.world_providers
            if provider.connection_id
        }
        host_owned_resource_types = {
            ResourceType.TASK.value,
            ResourceType.ARTIFACT.value,
            ResourceType.PREPARED_ACTION.value,
        }
        declared_credentials = set(self.required_secrets + self.optional_secrets)
        for capability in self.capabilities:
            if capability.transmission:
                for route in capability.transmission.routes:
                    for field in route.fields:
                        if (
                            field.source == "credential"
                            and field.binding not in declared_credentials
                        ):
                            raise ValueError("transmission credential must bind a declared secret")
            if not capability.connection_id:
                continue
            available_types = provider_resource_types.get(capability.connection_id, set())
            undeclared = (
                {
                    output.resource_type.value
                    if isinstance(output.resource_type, ResourceType)
                    else str(output.resource_type)
                    for output in capability.produces
                }
                - available_types
                - host_owned_resource_types
            )
            if undeclared:
                raise ValueError(
                    f"capability {capability.id!r} produces resource types not declared by "
                    f"provider {capability.connection_id!r}: " + ", ".join(sorted(undeclared))
                )
        for provider in self.world_providers:
            for resource in provider.resource_types:
                resource_id = (
                    resource.id.value if isinstance(resource.id, ResourceType) else str(resource.id)
                )
                for field_name, capability_id in (
                    ("search_capability", resource.search_capability),
                    ("inspect_capability", resource.inspect_capability),
                ):
                    if capability_id and capability_id not in capability_map:
                        raise ValueError(
                            f"world provider resource {resource_id!r} {field_name} references "
                            f"unknown capability {capability_id!r}"
                        )
                if provider.health_capability and provider.health_capability not in capability_map:
                    raise ValueError(
                        f"world provider {provider.id!r} references unknown health capability "
                        f"{provider.health_capability!r}"
                    )
        action_ids = set(action_ids_list)
        for action in self.reviewable_actions:
            execute = capability_map.get(action.execute_capability)
            if execute is None:
                raise ValueError(
                    f"reviewable action {action.id!r} references unknown execution capability "
                    f"{action.execute_capability!r}"
                )
            if execute.effect != CapabilityEffect.EXTERNAL_WRITE:
                raise ValueError("reviewable execution capability must use external_write")
            if execute.exposure != CapabilityExposure.HOST:
                raise ValueError("reviewable execution capability must be host-only")
            if execute.connection_id != action.connection_id:
                raise ValueError("reviewable execution capability connection does not match action")
            if execute.reviewable_action_id != action.id:
                raise ValueError("reviewable execution capability must name its reviewable action")
            execute_inputs = {str(item.semantic_field): item for item in execute.inputs}
            for semantic, target in action.argument_map.items():
                semantic_name = _enum_value(semantic)
                input_binding = execute_inputs.get(semantic_name)
                if input_binding is None:
                    raise ValueError(
                        f"argument_map semantic field {semantic_name!r} is not declared "
                        f"by execution capability {execute.id!r}"
                    )
                if input_binding.argument_name != target:
                    raise ValueError(
                        f"argument_map for {semantic_name!r} must use the capability "
                        f"argument {input_binding.argument_name!r}"
                    )
                if semantic_name == ReviewableActionField.ATTACHMENTS.value and not (
                    input_binding.kind == "resource"
                    and _is_artifact_type(input_binding.resource_type)
                    and input_binding.artifact is not None
                    and input_binding.many
                ):
                    raise ValueError(
                        "argument_map attachments must map to a many artifact input "
                        "with an artifact specification"
                    )
            missing_inputs = {
                str(item.semantic_field)
                for item in execute.inputs
                if item.required and str(item.semantic_field) not in action.argument_map
            }
            if missing_inputs:
                raise ValueError(
                    "argument_map is missing required execution inputs: "
                    + ", ".join(sorted(missing_inputs))
                )
            if action.prepare_capability:
                prepare = capability_map.get(action.prepare_capability)
                if prepare is None:
                    raise ValueError(
                        f"reviewable action {action.id!r} references unknown preparation capability "
                        f"{action.prepare_capability!r}"
                    )
                if prepare.effect == CapabilityEffect.EXTERNAL_WRITE:
                    raise ValueError("reviewable preparation capability cannot use external_write")
                if prepare.exposure != CapabilityExposure.MODEL:
                    raise ValueError("reviewable preparation capability must be model-exposed")
                if prepare.connection_id != action.connection_id:
                    raise ValueError(
                        "reviewable preparation capability connection does not match action"
                    )
        orphan_refs = {
            capability.reviewable_action_id
            for capability in self.capabilities
            if capability.reviewable_action_id
        } - action_ids
        if orphan_refs:
            raise ValueError("capabilities reference unknown reviewable action IDs")
        for capability in self.capabilities:
            if capability.reviewable_action_id:
                action = next(
                    item
                    for item in self.reviewable_actions
                    if item.id == capability.reviewable_action_id
                )
                if action.execute_capability != capability.id:
                    raise ValueError(
                        "reviewable_action_id may only be declared on the action execution capability"
                    )
        return self

    @model_validator(mode="after")
    def _validate_task_types(self) -> "PluginManifest":
        if self.task_types is None:
            return self
        if not self.task_types:
            raise ValueError("task_types must not be empty; omit the field or use null")
        capability_ids = {capability.id for capability in self.capabilities}
        prefix = self.id.replace("-", "_")
        seen_task_type_ids: set[str] = set()
        covered_by: dict[str, str] = {}
        covered_skills_by: dict[str, str] = {}
        for task_type in self.task_types:
            if task_type.id in seen_task_type_ids:
                raise ValueError(f"task_types must not contain duplicate IDs: {task_type.id!r}")
            seen_task_type_ids.add(task_type.id)
            type_prefix = task_type.id.split(".", 1)[0]
            if type_prefix != prefix:
                raise ValueError(
                    f"task type {task_type.id!r} must use prefix {prefix!r} for plugin {self.id!r}"
                )
            seen_capabilities: set[str] = set()
            for capability_id in task_type.covers.capabilities:
                if capability_id in seen_capabilities:
                    raise ValueError(
                        f"task type {task_type.id!r} covers capability "
                        f"{capability_id!r} more than once"
                    )
                seen_capabilities.add(capability_id)
                if capability_id not in capability_ids:
                    raise ValueError(
                        f"task type {task_type.id!r} covers unknown or foreign "
                        f"capability {capability_id!r} not declared in this manifest"
                    )
                if capability_id in covered_by:
                    raise ValueError(
                        f"capability {capability_id!r} is covered by more than one "
                        f"task type: {covered_by[capability_id]!r} and "
                        f"{task_type.id!r}"
                    )
                covered_by[capability_id] = task_type.id
            seen_skills: set[str] = set()
            for skill_name in task_type.covers.skills:
                if skill_name in seen_skills:
                    raise ValueError(
                        f"task type {task_type.id!r} covers skill {skill_name!r} more than once"
                    )
                seen_skills.add(skill_name)
                if skill_name in covered_skills_by:
                    raise ValueError(
                        f"skill {skill_name!r} is covered by more than one "
                        f"task type: {covered_skills_by[skill_name]!r} and "
                        f"{task_type.id!r}"
                    )
                covered_skills_by[skill_name] = task_type.id
        return self

    @model_validator(mode="after")
    def _validate_routines(self) -> "PluginManifest":
        if self.routines is None:
            return self
        if not self.routines:
            raise ValueError("routines must not be empty; omit the field or use null")
        task_type_ids = {task_type.id for task_type in self.task_types or []}
        prefix = self.id.replace("-", "_")
        seen_routine_ids: set[str] = set()
        for routine in self.routines:
            if routine.id in seen_routine_ids:
                raise ValueError(f"routines must not contain duplicate IDs: {routine.id!r}")
            seen_routine_ids.add(routine.id)
            routine_prefix = routine.id.split(".", 1)[0]
            if routine_prefix != prefix:
                raise ValueError(
                    f"routine {routine.id!r} must use prefix {prefix!r} for plugin {self.id!r}"
                )
            if routine.task_type not in task_type_ids:
                raise ValueError(
                    f"routine {routine.id!r} references task_type "
                    f"{routine.task_type!r} not declared in this manifest"
                )
        return self

    @model_validator(mode="after")
    def _validate_operator_profiles(self) -> "PluginManifest":
        flows = [f for f in self.admin_flows if f.kind == PluginAdminFlowKind.OPERATOR_SETUP]
        if flows and (not self.operator_profiles or len(flows) != 1):
            raise ValueError("operator_setup requires operator_profiles and a single setup flow")
        if len({f.id for f in self.admin_flows}) != len(self.admin_flows):
            raise ValueError("duplicate admin flow id")
        if self.operator_profiles:
            capability_map = {capability.id: capability for capability in self.capabilities}
            violations = check_operator_profiles(
                self.operator_profiles, capabilities=capability_map
            )
            if violations:
                raise ValueError("operator profiles are invalid: " + "; ".join(violations))
        return self

    @model_validator(mode="after")
    def _validate_operator_recommended_permission(self) -> "PluginManifest":
        # An operator role binding has its own approval path (the profile grant), so a
        # capability bound to a role must not recommend acting without asking. Naming the
        # capability here follows the capability validators; the role/profile identify
        # the binding that forbids the recommendation.
        if not self.operator_profiles:
            return self
        capability_map = {capability.id: capability for capability in self.capabilities}
        for profile in self.operator_profiles:
            for role, capability_id in profile.roles.model_dump().items():
                capability = capability_map.get(capability_id)
                if capability is None or capability.recommended_permission is None:
                    continue
                value = _enum_value(capability.recommended_permission)
                if value in (
                    RecommendedPermission.WITHOUT_ASKING.value,
                    RecommendedPermission.WITHOUT_ASKING_WHEN_REQUESTED.value,
                ):
                    raise ValueError(
                        f"capability {capability_id!r} must not recommend "
                        f"recommended_permission {value!r} while bound as "
                        f"operator profile {profile.id!r} role {role!r}: an operator "
                        "binding has its own approval path"
                    )
        return self

    @model_validator(mode="after")
    def _validate_health_tool(self) -> "PluginManifest":
        if self.health is not None:
            matches = [c for c in self.capabilities if c.tool == self.health.tool]
            if not matches:
                raise ValueError(
                    f"health.tool {self.health.tool!r} must be a declared capability tool"
                )
            # The Host calls the health tool on its own schedule, with no turn and no approval:
            # it must never change anything at the provider.
            if any(str(getattr(c.effect, "value", c.effect)) != "read" for c in matches):
                raise ValueError(f"health.tool {self.health.tool!r} must be a read capability")
        return self

    @field_validator("remote_endpoints")
    @classmethod
    def _validate_remote_endpoints(cls, value: List[str]) -> List[str]:
        import ipaddress
        from urllib.parse import urlparse

        endpoints: List[str] = []
        for item in value:
            parsed = urlparse(item)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("remote_endpoints must be absolute http/https URLs")
            # Block SSRF targets: localhost, loopback, private/link-local/reserved IP ranges.
            hostname = parsed.hostname or ""
            if hostname.lower() in ("localhost", "localhost.localdomain", ""):
                raise ValueError(f"remote_endpoint {item!r} targets a private/internal address")
            try:
                ip = ipaddress.ip_address(hostname)
            except ValueError:
                ip = None  # hostname (not IP literal) — cannot statically determine

            if ip is not None and (
                ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_reserved
            ):
                raise ValueError(f"remote_endpoint {item!r} targets a private/internal address")
            if item not in endpoints:
                endpoints.append(item)
        return endpoints

    @classmethod
    def from_json_bytes(cls, raw: bytes) -> "PluginManifest":
        """Parse a plugin manifest from raw JSON bytes."""
        return cls.model_validate(json.loads(raw.decode("utf-8")))

    @classmethod
    def from_file(cls, path: Path) -> "PluginManifest":
        """Load a manifest from plugin.json on disk."""
        return cls.from_json_bytes(path.read_bytes())

    def to_file(self, path: Path) -> None:
        """Write this manifest to a plugin.json file."""
        path.write_text(
            json.dumps(self.model_dump(mode="json", exclude_none=True), indent=2) + "\n",
            encoding="utf-8",
        )
