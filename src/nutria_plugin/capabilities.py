"""Typed resource and capability contracts for Nutria plugin manifests."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .domains import is_valid_domain, normalize_domains
from .hierarchy import HierarchicalAttributeDescriptor
from .transmissions import TransmissionContract


_RESOURCE_TYPE_PATTERN = r"^[a-z][a-z0-9_.-]{0,127}$"
_MEDIA_TYPE_PATTERN = r"^[a-z0-9!#$&^_.+-]+/(?:[a-z0-9!#$&^_.+-]+|\*)$"
_FAMILY_VERB_REF_PATTERN = (
    r"^[a-z][a-z0-9_]{0,40}(?:\.[a-z][a-z0-9_]{0,40}){2}@[1-9][0-9]*$"
)

#: Shape of an MCP tool name. The connection health contract uses the same pattern.
TOOL_NAME_PATTERN = r"^[a-zA-Z][a-zA-Z0-9_-]{0,127}$"

#: Maximum artifact payload size, matching the Host artifact store's per-file limit.
MAX_ARTIFACT_BYTES = 26_214_400

#: The audience vocabulary shared with the Host. Unknown values fail validation.
AUDIENCE_VOCABULARY = frozenset({"public_customer", "private_internal", "team_internal"})


class CapabilityEffect(str, Enum):
    READ = "read"
    WRITE = "write"
    EXTERNAL_WRITE = "external_write"


class EffectScope(str, Enum):
    """Where a capability's effect lands, orthogonal to the read/write authority dimension.

    ``effect_scope`` never decides what may complete an Objective. A completion expectation
    exists only when the capability explicitly declares completion evidence.
    """

    AGENT_LOCAL = "agent_local"
    INTERNAL_STATE = "internal_state"
    LIFECYCLE = "lifecycle"
    WORLD = "world"


class DataClass(str, Enum):
    """Disclosure class of one structured input or output field."""

    NON_PERSONAL = "non_personal"
    BUSINESS_RESOURCE_IDENTIFIER = "business_resource_identifier"
    OPERATIONAL_IDENTIFIER = "operational_identifier"
    PERSONAL_IDENTIFIER = "personal_identifier"
    PERSONAL_CONTENT = "personal_content"
    SPECIAL_CATEGORY = "special_category"


#: Output classes the Host treats as private for an outside audience.
PRIVATE_OUTPUT_CLASSES = frozenset(
    {DataClass.PERSONAL_IDENTIFIER, DataClass.PERSONAL_CONTENT, DataClass.SPECIAL_CATEGORY}
)


class CapabilityExposure(str, Enum):
    """Who may invoke a graph-visible capability."""

    MODEL = "model"
    HOST = "host"
    ADMIN = "admin"


class RecommendedPermission(str, Enum):
    """A plugin's recommendation for whether the agent may act without asking a person.

    This is never a grant: the Host decides, and an administrator may later override the
    recommendation per brand. ``None`` on the capability means "not stated"; the Host then
    treats the capability as it did before this field existed. ``without_asking`` covers
    scheduled or background work too; ``without_asking_when_requested`` covers only a turn
    answering a person's request.
    """

    WITHOUT_ASKING = "without_asking"
    WITHOUT_ASKING_WHEN_REQUESTED = "without_asking_when_requested"
    ASK = "ask"


class NonCallableReason(BaseModel):
    """Safe explanation for a graph-visible capability that the model cannot load."""

    code: str = Field(..., pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    safe_summary: str = Field(..., min_length=1, max_length=500)

    model_config = {"extra": "forbid"}


class PreparedActionDescriptor(BaseModel):
    """Portable exact-preview contract used by every Nutria host."""

    preview_argument: str = Field(..., pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,127}$")
    preview_value: Any
    execute_value: Any
    ttl_seconds: int = Field(..., ge=60, le=86_400)

    model_config = {"extra": "forbid"}


class IdempotencyDescriptor(BaseModel):
    """Execution idempotency contract for a capability."""

    argument_name: str = Field(..., pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,127}$")
    required_for_execution: bool

    model_config = {"extra": "forbid"}


CompletionBasis = Literal[
    "provider_outcome",
    "confirmed_mutation",
    "verified_readback",
    "delivery_confirmation",
    "prepared_action",
]


class CompletionDescriptor(BaseModel):
    """Explicit completion contract of a non-read capability.

    ``evidence="declared"``: the listed receipts, combined with ``basis``, establish the
    effect. ``evidence="none"``: the capability produces no completion evidence and never
    creates a completion expectation (terminal, notebook, scratch state).
    """

    evidence: Literal["declared", "none"]
    receipts: list[str] = Field(default_factory=list)
    basis: CompletionBasis | None = None
    targets: Literal["single", "all_requested"] = "single"

    model_config = {"extra": "forbid"}

    @field_validator("receipts")
    @classmethod
    def _validate_receipts(cls, value: list[str]) -> list[str]:
        import re

        cleaned = list(dict.fromkeys(item.strip() for item in value if item.strip()))
        for receipt in cleaned:
            if not re.fullmatch(r"^[a-z][a-z0-9_.-]{0,127}$", receipt):
                raise ValueError("completion receipts must be stable lowercase identifiers")
        return cleaned

    @model_validator(mode="after")
    def _validate_evidence(self) -> "CompletionDescriptor":
        if self.evidence == "declared":
            if not self.receipts:
                raise ValueError("declared completion evidence requires receipts")
            if self.basis is None:
                raise ValueError("declared completion evidence requires a basis")
        else:
            if self.receipts or self.basis is not None:
                raise ValueError("completion evidence 'none' must not declare receipts or basis")
            if self.targets != "single":
                raise ValueError("completion evidence 'none' cannot constrain targets")
        return self


class ResourceType(str, Enum):
    """Stable resource type identifiers.

    Provider-named members (``email_*``, ``whatsapp_*``, ``trello_*``, ``mrw_*``) are deprecated
    since SDK 0.10: a plugin declares its own namespaced resource types in ``world_providers``.
    They remain accepted with their current meaning until 1.0; 0.10 emits no warning for them.
    """

    TENANT = "tenant"
    CLIENT = "client"
    BRAND = "brand"
    AGENT = "agent"
    SERVICE_PRINCIPAL = "service_principal"
    HUMAN_ACTOR = "human_actor"
    CUSTOMER_SESSION = "customer_session"
    CONNECTOR = "connector"
    TEAM = "team"
    AUTHORITY_GRANT = "authority_grant"
    CONVERSATION = "conversation"
    CHANNEL_CONVERSATION = "channel_conversation"
    MESSAGE = "message"
    CHANNEL_EVENT = "channel_event"
    ATTACHMENT = "attachment"
    CASE = "case"
    ORDER = "order"
    PREPARED_ACTION = "prepared_action"
    OPERATION = "operation"
    RESPONSE = "response"
    ARTIFACT = "artifact"
    CAPABILITY = "capability"
    CUSTOMER = "customer"
    PRODUCT = "product"
    FILE = "file"
    TASK = "task"
    # Deprecated provider-named members. Declare a namespaced resource type instead.
    EMAIL_THREAD = "email_thread"
    EMAIL_MESSAGE = "email_message"
    WHATSAPP_CHAT = "whatsapp_chat"
    WHATSAPP_MESSAGE = "whatsapp_message"
    WHATSAPP_ATTACHMENT = "whatsapp_attachment"
    TRELLO_BOARD = "trello_board"
    TRELLO_CARD = "trello_card"
    TRELLO_LABEL = "trello_label"
    MRW_SHIPMENT = "mrw_shipment"
    MRW_LABEL = "mrw_label"


class CapabilityRequirement(BaseModel):
    """Runtime requirement evaluated by the host before exposing a capability."""

    authority: Literal["read", "write_internal", "write_external"]
    audience: list[str] = Field(..., min_length=1)
    task_context: Literal["optional", "required", "forbidden"] = "optional"

    model_config = {"extra": "forbid"}

    @field_validator("audience")
    @classmethod
    def _validate_audience(cls, value: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(item.strip() for item in value if item.strip()))
        unknown = sorted(set(cleaned) - AUDIENCE_VOCABULARY)
        if unknown:
            raise ValueError(
                "capability audience must use "
                + ", ".join(sorted(AUDIENCE_VOCABULARY))
                + "; unknown: "
                + ", ".join(unknown)
            )
        return cleaned


class ResourceBinding(BaseModel):
    """A resource consumed or produced by a capability."""

    name: str = Field(..., pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    resource_type: ResourceType | str
    required: bool = True
    many: bool = False

    model_config = {"extra": "forbid"}

    @field_validator("resource_type")
    @classmethod
    def _validate_resource_type(cls, value: ResourceType | str) -> ResourceType | str:
        _validate_resource_type_id(value)
        return value


class ArtifactSpec(BaseModel):
    """File bytes travel with this input or output, within these limits.

    Without it an ``artifact`` input or output is a plain World reference, as before 0.9. With it the
    Host hands the plugin the file content for the current call (inputs) or stores the content the
    plugin returns (outputs). See ``nutria_plugin.artifacts``.

    ``max_items`` and ``max_total_bytes`` only bound a list-valued (``many``) input: at most
    ``max_items`` files (1 through 20, default 10) and, when ``max_total_bytes`` is set, at most that
    many bytes across the whole list.
    """

    media_types: list[str] = Field(..., min_length=1)
    max_bytes: int = Field(..., ge=1, le=MAX_ARTIFACT_BYTES)
    delivery: Literal["inline_base64"]
    max_items: int = Field(default=10, ge=1, le=20)
    max_total_bytes: int | None = Field(default=None, ge=1)

    model_config = {"extra": "forbid"}

    @field_validator("media_types")
    @classmethod
    def _validate_media_types(cls, value: list[str]) -> list[str]:
        import re

        normalized = [item.strip().lower() for item in value]
        if any(not re.fullmatch(_MEDIA_TYPE_PATTERN, item) for item in normalized):
            raise ValueError(
                "artifact media_types must be exact MIME types or major wildcards such as image/*"
            )
        if len(normalized) != len(set(normalized)):
            raise ValueError("artifact media_types must not contain duplicates")
        return normalized

    @model_validator(mode="after")
    def _validate_total_limit(self) -> "ArtifactSpec":
        if (
            self.max_total_bytes is not None
            and self.max_total_bytes > MAX_ARTIFACT_BYTES * self.max_items
        ):
            raise ValueError(
                "artifact max_total_bytes cannot exceed MAX_ARTIFACT_BYTES * max_items"
            )
        return self


class CapabilityInputBinding(BaseModel):
    """Maps a typed value or world resource to one plugin argument."""

    kind: Literal["value", "resource"]
    semantic_field: str = Field(..., pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    argument_name: str = Field(..., pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,127}$")
    resource_type: ResourceType | str | None = None
    required: bool = True
    data_class: DataClass
    artifact: ArtifactSpec | None = None
    #: A list-valued artifact input: the agent supplies a list of World artifact references, the Host
    #: delivers a list of wire objects and a prepared action freezes a list of descriptors. Allowed
    #: only on resource inputs of type artifact that declare an artifact specification.
    many: bool = False
    requires_provenance: bool = False
    accepted_origins: list[Literal["current_user", "world_resource"]] = Field(min_length=1)
    # ``conversation_contact``: this argument names the one person the conversation is with. When the host
    # runs the capability for an outside audience it sets the argument itself, whatever the model sent
    # or left empty. See ``nutria_plugin.conversation_scope``.
    scope: Literal["conversation_contact"] | None = None

    model_config = {"extra": "forbid"}

    @field_validator("resource_type")
    @classmethod
    def _validate_resource_type(cls, value: ResourceType | str | None) -> ResourceType | str | None:
        if value is not None:
            _validate_resource_type_id(value)
        return value

    @model_validator(mode="after")
    def _validate_kind(self) -> "CapabilityInputBinding":
        if self.artifact is not None and not (
            self.kind == "resource" and _is_artifact_type(self.resource_type)
        ):
            raise ValueError(
                "artifact specification is allowed only on resource inputs of type artifact"
            )
        if self.many and not (
            self.kind == "resource"
            and _is_artifact_type(self.resource_type)
            and self.artifact is not None
        ):
            raise ValueError(
                "many is allowed only on artifact inputs that declare an artifact specification"
            )
        if self.scope is not None:
            if self.kind != "value":
                raise ValueError("a conversation-scoped input must be a value input")
            if self.data_class != DataClass.PERSONAL_IDENTIFIER:
                raise ValueError("a conversation-scoped input must have data_class personal_identifier")
        if self.kind == "resource" and self.resource_type is None:
            raise ValueError("resource inputs require resource_type")
        if self.kind == "value" and self.resource_type is not None:
            raise ValueError("value inputs must not declare resource_type")
        if self.kind == "resource" and self.requires_provenance:
            raise ValueError("resource inputs already carry world_resource provenance")
        if self.kind == "resource" and "world_resource" not in self.accepted_origins:
            raise ValueError("resource inputs must accept world_resource evidence")
        return self


class CapabilityOutputBinding(BaseModel):
    """Maps one plugin result field to a typed resource output."""

    result_path: str = Field(..., pattern=r"^\$?(?:\.[a-zA-Z][a-zA-Z0-9_-]*)+$")
    resource_type: ResourceType | str
    output_name: str = Field(..., pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    many: bool = False
    data_class: DataClass
    artifact: ArtifactSpec | None = None

    model_config = {"extra": "forbid"}

    @field_validator("resource_type")
    @classmethod
    def _validate_resource_type(cls, value: ResourceType | str) -> ResourceType | str:
        _validate_resource_type_id(value)
        return value

    @model_validator(mode="after")
    def _validate_artifact_spec(self) -> "CapabilityOutputBinding":
        if self.artifact is not None and not _is_artifact_type(self.resource_type):
            raise ValueError("artifact specification is allowed only on outputs of type artifact")
        return self


def _is_artifact_type(value: ResourceType | str | None) -> bool:
    raw = value.value if isinstance(value, ResourceType) else value
    return raw == ResourceType.ARTIFACT.value


def _validate_resource_type_id(value: ResourceType | str) -> None:
    import re

    raw = value.value if isinstance(value, ResourceType) else str(value)
    if not re.fullmatch(_RESOURCE_TYPE_PATTERN, raw):
        raise ValueError("resource type must be a stable lowercase identifier")


class WorldProjectionDescriptor(BaseModel):
    """Named provider projection; payload fields remain provider-owned."""

    id: str = Field(..., pattern=r"^[a-z][a-z0-9_.-]{0,63}$")
    title: str = Field(..., min_length=1, max_length=160)
    description: str = Field(default="", max_length=1_000)
    fields: list[str] = Field(default_factory=list, max_length=64)
    sensitivity: str = Field(default="safe", pattern=r"^(safe|authorized)$")

    model_config = {"extra": "forbid"}


class ResourceTypeDescriptor(BaseModel):
    """How one provider exposes a stable resource namespace to the world."""

    id: ResourceType | str
    title: str = Field(..., min_length=1, max_length=160)
    description: str = Field(..., min_length=1, max_length=2_000)
    identity_fields: list[str] = Field(default_factory=list, min_length=1, max_length=16)
    version_field: str | None = Field(default=None, max_length=128)
    search_capability: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    inspect_capability: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    ttl_seconds: int = Field(default=300, ge=0, le=86_400)
    projections: list[WorldProjectionDescriptor] = Field(default_factory=list)

    model_config = {"extra": "forbid"}

    @field_validator("id")
    @classmethod
    def _validate_id(cls, value: ResourceType | str) -> ResourceType | str:
        _validate_resource_type_id(value)
        return value

    @model_validator(mode="after")
    def _validate_projections(self) -> "ResourceTypeDescriptor":
        ids = [item.id for item in self.projections]
        if len(ids) != len(set(ids)):
            raise ValueError("resource projections must not repeat IDs")
        return self


class WorldProviderDescriptor(BaseModel):
    """Static contract projected into the host-owned agent world graph."""

    id: str = Field(..., pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    title: str = Field(..., min_length=1, max_length=160)
    description: str = Field(..., min_length=1, max_length=2_000)
    connection_id: str | None = Field(
        default=None, pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,127}$"
    )
    health_capability: str | None = Field(
        default=None, pattern=r"^[a-z][a-z0-9_.-]{0,127}$"
    )
    resource_types: list[ResourceTypeDescriptor] = Field(default_factory=list, min_length=1)

    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def _validate_resources(self) -> "WorldProviderDescriptor":
        ids = [item.id.value if isinstance(item.id, ResourceType) else str(item.id) for item in self.resource_types]
        if len(ids) != len(set(ids)):
            raise ValueError("world provider resource types must not repeat IDs")
        return self


class CapabilityDescriptor(BaseModel):
    """Declarative capability contract shared by SDK, host, and plugins."""

    id: str = Field(..., pattern=r"^[a-z][a-z0-9_.-]{0,127}$")
    title: str = Field(..., min_length=1, max_length=160)
    description: str = Field(..., min_length=1, max_length=2_000)
    domains: list[str] = Field(..., min_length=1)
    #: Family verbs this capability implements, as ``<verb id>@<major>``. Optional; a 0.9
    #: manifest that does not use it is unchanged.
    implements: list[str] = Field(default_factory=list)
    effect: CapabilityEffect
    effect_scope: EffectScope
    tool: str = Field(..., pattern=TOOL_NAME_PATTERN)
    connection_id: str | None = Field(
        default=None, pattern=r"^[a-zA-Z][a-zA-Z0-9_-]{0,127}$"
    )
    consumes: list[ResourceBinding] = Field(default_factory=list)
    produces: list[CapabilityOutputBinding] = Field(default_factory=list)
    inputs: list[CapabilityInputBinding] = Field(default_factory=list)
    requirements: CapabilityRequirement
    exposure: CapabilityExposure
    non_callable_reason: NonCallableReason | None = None
    prepared_action: PreparedActionDescriptor | None = None
    idempotency: IdempotencyDescriptor | None = None
    provider_default_arguments: list[str] = Field(default_factory=list)
    completion: CompletionDescriptor | None = None
    hierarchical_attributes: list[HierarchicalAttributeDescriptor] = Field(default_factory=list)
    reviewable_action_id: str | None = Field(
        default=None, pattern=r"^[a-z][a-z0-9-]{0,63}$"
    )
    #: The plugin's recommendation, never a grant, for whether the agent may act without
    #: asking a person. Allowed only on ``effect: "write"`` capabilities; ``None`` means
    #: not stated and the Host treats the capability as it did before this field existed.
    recommended_permission: RecommendedPermission | None = None
    #: Optional transmission contract. ``None`` means not stated (legacy
    #: unknown); dumps excluding ``None`` values omit it, as before it existed.
    transmission: TransmissionContract | None = None

    model_config = {"extra": "forbid"}

    @field_validator("domains")
    @classmethod
    def _validate_domains(cls, value: list[str]) -> list[str]:
        normalized = normalize_domains(value)
        if len(normalized) != len(value):
            raise ValueError("capability domains must not contain duplicates")
        if any(not is_valid_domain(domain) for domain in normalized):
            raise ValueError(
                "capability domains must use a known business root or <root>.<slug> subdomain"
            )
        return list(normalized)

    @field_validator("implements")
    @classmethod
    def _validate_implements(cls, value: list[str]) -> list[str]:
        import re

        cleaned = [str(item).strip() for item in value]
        if len(cleaned) != len(set(cleaned)):
            raise ValueError("capability implements must not repeat a family verb")
        for item in cleaned:
            if not re.fullmatch(_FAMILY_VERB_REF_PATTERN, item):
                raise ValueError(
                    "capability implements entries must use '<verb id>@<major>', "
                    "for example 'shipping.shipment.create@1'"
                )
        return cleaned

    @model_validator(mode="after")
    def _validate_contract(self) -> "CapabilityDescriptor":
        if self.recommended_permission is not None:
            if self.effect != CapabilityEffect.WRITE:
                raise ValueError(
                    f"capability {self.id!r} may declare recommended_permission "
                    f"only with effect 'write', not {str(getattr(self.effect, 'value', self.effect))!r}"
                )
            if (
                self.recommended_permission
                in (
                    RecommendedPermission.WITHOUT_ASKING,
                    RecommendedPermission.WITHOUT_ASKING_WHEN_REQUESTED,
                )
                and self.prepared_action is not None
            ):
                value = str(
                    getattr(self.recommended_permission, "value", self.recommended_permission)
                )
                raise ValueError(
                    f"capability {self.id!r} must not recommend recommended_permission "
                    f"{value!r} with a prepared_action: a prepared action has "
                    "its own approval path"
                )
        if self.transmission is not None:
            phases = {
                phase
                for route in self.transmission.routes
                for phase in route.phases
            }
            if self.effect == CapabilityEffect.READ:
                if phases & {"preview", "execute"}:
                    raise ValueError(
                        f"capability {self.id!r} is a read capability and must not "
                        "declare transmission preview or execute phases"
                    )
            elif "read" in phases:
                raise ValueError(
                    f"capability {self.id!r} is a write capability and must not "
                    "declare a transmission read phase"
                )
            if (
                "preview" in phases
                and self.prepared_action is None
                and not self.reviewable_action_id
            ):
                raise ValueError(
                    f"capability {self.id!r} declares a transmission preview phase "
                    "without a prepared_action or reviewable_action_id: a preview "
                    "phase requires a prepared_action or reviewable_action_id"
                )
        if self.exposure == CapabilityExposure.MODEL and self.non_callable_reason is not None:
            raise ValueError("model exposure must not declare non_callable_reason")
        if self.exposure != CapabilityExposure.MODEL and self.non_callable_reason is None:
            raise ValueError("host/admin exposure requires non_callable_reason")
        if (
            self.reviewable_action_id
            and self.effect == CapabilityEffect.EXTERNAL_WRITE
            and self.exposure == CapabilityExposure.MODEL
        ):
            raise ValueError("reviewable delivery capabilities must be host-only")
        if self.provider_default_arguments:
            if self.prepared_action is None:
                raise ValueError("provider_default_arguments require a prepared_action")
            if len(set(self.provider_default_arguments)) != len(self.provider_default_arguments):
                raise ValueError("provider_default_arguments must not repeat an argument")
            optional_inputs = {
                item.argument_name for item in self.inputs if not item.required
            }
            controls = {self.prepared_action.preview_argument}
            if self.idempotency is not None:
                controls.add(self.idempotency.argument_name)
            for argument in self.provider_default_arguments:
                if argument in controls:
                    raise ValueError("provider_default_arguments must not name a control argument")
                if argument not in optional_inputs:
                    raise ValueError(
                        "provider_default_arguments must name optional declared inputs"
                    )
        attributes = [item.attribute for item in self.hierarchical_attributes]
        if len(attributes) != len(set(attributes)):
            raise ValueError("hierarchical_attributes must not repeat an attribute")
        if self.hierarchical_attributes and self.effect == CapabilityEffect.READ:
            raise ValueError("hierarchical attribute operations require a write capability")
        input_names = [item.semantic_field for item in self.inputs]
        if len(input_names) != len(set(input_names)):
            raise ValueError("capability inputs must not repeat semantic fields")
        scoped = [item for item in self.inputs if item.scope is not None]
        if len(scoped) > 1:
            raise ValueError("a capability may scope only one input to the conversation contact")
        if scoped and self.effect != CapabilityEffect.READ:
            raise ValueError("only read capabilities may scope an input to the conversation contact")
        if scoped and "public_customer" not in self.requirements.audience:
            raise ValueError(
                "a conversation-scoped input requires the public_customer audience"
            )
        if "public_customer" in self.requirements.audience:
            if self.effect != CapabilityEffect.READ:
                raise ValueError("only read capabilities may be offered to the public_customer audience")
            others = [
                item
                for item in self.inputs
                if item.scope is None and item.data_class == DataClass.PERSONAL_IDENTIFIER
            ]
            if others:
                raise ValueError(
                    "a public_customer capability must not take another person-identifying input: "
                    "scope it to the conversation contact"
                )
            if not scoped and any(
                out.data_class in PRIVATE_OUTPUT_CLASSES for out in self.produces
            ):
                raise ValueError(
                    "a public_customer capability that returns personal or identifying content "
                    "must scope an input to the conversation contact"
                )
        output_names = [item.output_name for item in self.produces]
        if len(output_names) != len(set(output_names)):
            raise ValueError("capability outputs must not repeat output names")
        # A root that carries a family contract is claimed by implementing one of its verbs. A
        # capability outside the family declares a provider subdomain instead.
        from .families import family_roots

        declared_family_roots = {reference.split(".", 1)[0] for reference in self.implements}
        bare_family_roots = sorted(
            (set(self.domains) & family_roots()) - declared_family_roots
        )
        if bare_family_roots:
            raise ValueError(
                "capability domain "
                + ", ".join(repr(item) for item in bare_family_roots)
                + " is a family root; declare a provider subdomain <root>.<slug> "
                "or implement a verb of that family"
            )
        # --- effect / effect_scope / completion coherence -------------------------------
        if self.effect == CapabilityEffect.EXTERNAL_WRITE and self.exposure == CapabilityExposure.MODEL:
            if self.prepared_action is None:
                raise ValueError("model-selectable external writes require prepared_action")
        if self.effect == CapabilityEffect.READ:
            if self.completion is not None:
                raise ValueError("read capabilities observe; they must not declare completion")
            if self.effect_scope == EffectScope.WORLD and self.prepared_action is not None:
                raise ValueError("read capabilities cannot declare a prepared action")
        else:
            if self.completion is None:
                raise ValueError(
                    "non-read capabilities must declare completion explicitly "
                    "(evidence 'declared' or 'none')"
                )
        if self.effect == CapabilityEffect.EXTERNAL_WRITE and self.effect_scope != EffectScope.WORLD:
            raise ValueError("external_write capabilities must have effect_scope 'world'")
        if self.effect_scope == EffectScope.AGENT_LOCAL:
            if self.completion is not None and self.completion.evidence != "none":
                raise ValueError("agent_local capabilities cannot declare completion evidence")
        world_write = self.effect_scope == EffectScope.WORLD and self.effect != CapabilityEffect.READ
        if world_write and self.exposure == CapabilityExposure.MODEL:
            if self.completion is None or self.completion.evidence != "declared":
                raise ValueError(
                    "model-selectable world writes require declared completion evidence"
                )
            if self.idempotency is None or not self.idempotency.required_for_execution:
                raise ValueError("model-selectable world writes require execution idempotency")
        if self.prepared_action is not None and self.effect == CapabilityEffect.READ:
            raise ValueError("prepared_action requires a write capability")
        if self.exposure == CapabilityExposure.MODEL and self.effect == CapabilityEffect.READ:
            if not self.produces:
                raise ValueError("model-selectable reads require declared outputs")
        if self.exposure == CapabilityExposure.MODEL and self.effect in {
            CapabilityEffect.WRITE,
            CapabilityEffect.EXTERNAL_WRITE,
        }:
            if not self.inputs:
                raise ValueError("model-selectable writes require declared inputs")
        if self.implements:
            from .families import check_family_conformance

            violations = check_family_conformance(self)
            if violations:
                raise ValueError(
                    "capability family conformance failed: " + "; ".join(violations)
                )
        return self
