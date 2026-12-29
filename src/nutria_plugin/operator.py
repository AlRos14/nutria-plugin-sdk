"""Level-2 UNIX server operator profiles, entries, health facts and session facts.

A *server profile* is the manifest's declaration of one UNIX server an agent may enter. It is
independent of any application stack: no website, git, SQL or PHP is required. The optional
``workspace_root`` is an absolute non-root POSIX path or ``None``; utilities without a workspace
use shell/files as the selected UNIX identity and make no global changes. A *layer* is an
independent UNIX identity template per agent (``0 observe``, ``1 work``, ``2 services``,
``3 administration``). Layer numbers are independent templates, never cumulative levels of
power: what an identity may do comes from its groups, ACLs and delegated privileges.

A *server entry* records the requested binding (``server_ref``, ``profile_id``, ``layer``,
``justification`` and optional ``window_seconds``) plus the Host-frozen destination and expiry
(``host``, ``bound_fingerprint``, ``expires_at`` and optional ``workspace_root``/``domain_ref``).

*Operator health facts* describe one provider account per UNIX identity: profile, server, host,
user, layer, connection mode, optional workspace root, the bound and structural fingerprints and
the available guarantees.

A *session fact* is the typed close receipt: what the entry created, modified and deleted, the diff
artifact and its hash, the commit and its parent, the verification of the profile's checks and the
rollback handle. Plugins report it as ``operation_facts.session_facts`` or inside
``operation_facts.provider_receipt.session_facts``; ``OperationFacts`` lifts the nested form into
its typed field.

The mechanism here is generic: it validates data. It contains no domain logic, no provider name and
no command interpretation. ``OPERATOR_PROFILE_CONFORMANCE_VECTORS``,
``OPERATOR_PATH_CONFORMANCE_VECTORS`` and ``SESSION_FACTS_CONFORMANCE_VECTORS`` are shared cases
for plugin tests and Host adapters.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, datetime
from enum import Enum, IntEnum
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal, Union
from urllib.parse import urlparse

from pydantic import (
    BaseModel,
    BeforeValidator,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from .domains import is_valid_domain

# -------------------------------------------------------------------------------------------------
# Stable runtime facts a plugin reports when it refuses an operator operation.
# -------------------------------------------------------------------------------------------------

#: A second session already holds an atomic claim on this path.
OPERATOR_FILE_CLAIMED = "OPERATOR_FILE_CLAIMED"
#: Uncommitted changes no open entry claims were found at open (for example a person's edit).
OPERATOR_DOMAIN_DIRTY = "OPERATOR_DOMAIN_DIRTY"
#: A later commit touched the rollback target; the revert does not apply cleanly.
OPERATOR_ROLLBACK_CONFLICT = "OPERATOR_ROLLBACK_CONFLICT"
#: The Task traces back to an external actor or event; level 2 is internal-only.
OPERATOR_EXTERNAL_ORIGIN = "OPERATOR_EXTERNAL_ORIGIN"
#: The server grants more than the approved profile (permission preflight failed).
OPERATOR_GRANT_EXCEEDED = "OPERATOR_GRANT_EXCEEDED"
#: No active grant covers this store, agent, server, profile or operation.
OPERATOR_NOT_GRANTED = "OPERATOR_NOT_GRANTED"
#: The entry window ended before the operation.
OPERATOR_ENTRY_EXPIRED = "OPERATOR_ENTRY_EXPIRED"
#: A person revoked the entry; the next operator call is refused.
OPERATOR_ENTRY_REVOKED = "OPERATOR_ENTRY_REVOKED"
#: The grant (or the profile) does not allow this layer for this entry.
OPERATOR_LAYER_NOT_GRANTED = "OPERATOR_LAYER_NOT_GRANTED"
#: The OpenSSH user certificate for this entry has expired (sshd refuses it on its own).
OPERATOR_CERTIFICATE_EXPIRED = "OPERATOR_CERTIFICATE_EXPIRED"

#: Every runtime operator error code, for a Host or plugin that iterates the closed set.
OPERATOR_ERROR_CODES = frozenset(
    {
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
)

OperatorErrorCode = Literal[
    "OPERATOR_FILE_CLAIMED",
    "OPERATOR_DOMAIN_DIRTY",
    "OPERATOR_ROLLBACK_CONFLICT",
    "OPERATOR_EXTERNAL_ORIGIN",
    "OPERATOR_GRANT_EXCEEDED",
    "OPERATOR_NOT_GRANTED",
    "OPERATOR_ENTRY_EXPIRED",
    "OPERATOR_ENTRY_REVOKED",
    "OPERATOR_LAYER_NOT_GRANTED",
    "OPERATOR_CERTIFICATE_EXPIRED",
]

# -------------------------------------------------------------------------------------------------
# Profile validation codes. Each may carry a ``:<detail>`` suffix; details never echo a secret.
# -------------------------------------------------------------------------------------------------

OPERATOR_PROFILE_MALFORMED = "OPERATOR_PROFILE_MALFORMED"
OPERATOR_PROFILE_INVALID_DOMAIN_REF = "OPERATOR_PROFILE_INVALID_DOMAIN_REF"
OPERATOR_PROFILE_WORKSPACE_ROOT_INVALID = "OPERATOR_PROFILE_WORKSPACE_ROOT_INVALID"
OPERATOR_PROFILE_PATH_MALFORMED = "OPERATOR_PROFILE_PATH_MALFORMED"
OPERATOR_PROFILE_PATH_TRAVERSAL = "OPERATOR_PROFILE_PATH_TRAVERSAL"
OPERATOR_PROFILE_PATH_OUTSIDE_WORKSPACE_ROOT = (
    "OPERATOR_PROFILE_PATH_OUTSIDE_WORKSPACE_ROOT"
)
OPERATOR_PROFILE_DUPLICATE_TRANSPORT = "OPERATOR_PROFILE_DUPLICATE_TRANSPORT"
OPERATOR_PROFILE_DUPLICATE_SETTINGS_SLOT = "OPERATOR_PROFILE_DUPLICATE_SETTINGS_SLOT"
OPERATOR_PROFILE_DUPLICATE_SMOKE_CHECK_ID = "OPERATOR_PROFILE_DUPLICATE_SMOKE_CHECK_ID"
OPERATOR_PROFILE_DUPLICATE_ID = "OPERATOR_PROFILE_DUPLICATE_ID"
OPERATOR_PROFILE_DUPLICATE_BULK_PATH = "OPERATOR_PROFILE_DUPLICATE_BULK_PATH"
OPERATOR_PROFILE_DUPLICATE_LAYER2_SERVICE = "OPERATOR_PROFILE_DUPLICATE_LAYER2_SERVICE"
OPERATOR_PROFILE_DUPLICATE_LAYER = "OPERATOR_PROFILE_DUPLICATE_LAYER"
OPERATOR_PROFILE_DUPLICATE_LAYER_CONFIG = "OPERATOR_PROFILE_DUPLICATE_LAYER_CONFIG"
OPERATOR_PROFILE_LAYER_CONFIG_UNSUPPORTED = "OPERATOR_PROFILE_LAYER_CONFIG_UNSUPPORTED"
OPERATOR_PROFILE_INVALID_LAYER = "OPERATOR_PROFILE_INVALID_LAYER"
OPERATOR_PROFILE_INVALID_LAYER_WINDOW = "OPERATOR_PROFILE_INVALID_LAYER_WINDOW"
OPERATOR_PROFILE_INVALID_RESOURCE_LIMITS = "OPERATOR_PROFILE_INVALID_RESOURCE_LIMITS"
OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY = "OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY"
OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE = "OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE"
OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED = "OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED"

# -------------------------------------------------------------------------------------------------
# Entry and health-fact validation codes.
# -------------------------------------------------------------------------------------------------

OPERATOR_ENTRY_MALFORMED = "OPERATOR_ENTRY_MALFORMED"
OPERATOR_ENTRY_INVALID_WINDOW = "OPERATOR_ENTRY_INVALID_WINDOW"
OPERATOR_ENTRY_PROFILE_MISMATCH = "OPERATOR_ENTRY_PROFILE_MISMATCH"
OPERATOR_ENTRY_LAYER_UNSUPPORTED = "OPERATOR_ENTRY_LAYER_UNSUPPORTED"
OPERATOR_ENTRY_INVALID_DOMAIN_REF = "OPERATOR_ENTRY_INVALID_DOMAIN_REF"
OPERATOR_ENTRY_WORKSPACE_ROOT_INVALID = "OPERATOR_ENTRY_WORKSPACE_ROOT_INVALID"
OPERATOR_HEALTH_FACTS_MALFORMED = "OPERATOR_HEALTH_FACTS_MALFORMED"

# -------------------------------------------------------------------------------------------------
# Settings binding codes. ``bind_operator_profile`` never silently falls back to a placeholder.
# -------------------------------------------------------------------------------------------------

OPERATOR_PROFILE_BINDING_MISSING = "OPERATOR_PROFILE_BINDING_MISSING"
OPERATOR_PROFILE_BINDING_INVALID = "OPERATOR_PROFILE_BINDING_INVALID"

# -------------------------------------------------------------------------------------------------
# Runtime path helpers. Profile field validators translate these into OPERATOR_PROFILE_* codes.
# -------------------------------------------------------------------------------------------------

OPERATOR_PATH_MALFORMED = "OPERATOR_PATH_MALFORMED"
OPERATOR_PATH_TRAVERSAL = "OPERATOR_PATH_TRAVERSAL"
OPERATOR_PATH_OUTSIDE_WORKSPACE_ROOT = "OPERATOR_PATH_OUTSIDE_WORKSPACE_ROOT"

# -------------------------------------------------------------------------------------------------
# Session-facts validation codes.
# -------------------------------------------------------------------------------------------------

SESSION_FACTS_MALFORMED = "SESSION_FACTS_MALFORMED"
SESSION_FACTS_DIFF_INCOMPLETE = "SESSION_FACTS_DIFF_INCOMPLETE"
SESSION_FACTS_COMMIT_INCOMPLETE = "SESSION_FACTS_COMMIT_INCOMPLETE"
SESSION_FACTS_VERIFICATION_INCOHERENT = "SESSION_FACTS_VERIFICATION_INCOHERENT"
SESSION_FACTS_DUPLICATE_CHECK = "SESSION_FACTS_DUPLICATE_CHECK"
SESSION_FACTS_ROLLBACK_INCOMPLETE = "SESSION_FACTS_ROLLBACK_INCOMPLETE"
SESSION_FACTS_ROLLBACK_COMMIT_MISMATCH = "SESSION_FACTS_ROLLBACK_COMMIT_MISMATCH"
SESSION_FACTS_CONFLICT = "SESSION_FACTS_CONFLICT"
SESSION_FACTS_OPERATION_VERIFICATION_MISMATCH = (
    "SESSION_FACTS_OPERATION_VERIFICATION_MISMATCH"
)

_PROFILE_VIOLATION_RE = re.compile(r"OPERATOR_(?:PROFILE|PATH)_[A-Z0-9_]+(?::[^;]+)?")
_ENTRY_VIOLATION_RE = re.compile(r"OPERATOR_ENTRY_[A-Z0-9_]+(?::[^;]+)?")
_HEALTH_VIOLATION_RE = re.compile(r"OPERATOR_HEALTH_FACTS_[A-Z0-9_]+(?::[^;]+)?")
_SESSION_VIOLATION_RE = re.compile(r"SESSION_FACTS_[A-Z0-9_]+(?::[^;]+)?")
_SHA_RE = re.compile(r"^[0-9a-f]{7,64}$")
_SHA256_RE = r"^[0-9a-f]{64}$"
_ENTRY_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_SERVER_REF = r"^[A-Za-z0-9][A-Za-z0-9_.:/:-]{0,255}$"
_SERVER_REF_RE = re.compile(_SERVER_REF)
_PROFILE_ID_RE = r"^[a-z][a-z0-9-]{0,63}$"
_UNIX_NAME = r"^[a-z_][a-z0-9_.-]{0,31}$"
_SMOKE_ID = r"^[a-z][a-z0-9-]{0,63}$"
_CAPABILITY_ID = r"^[a-z][a-z0-9_.-]{0,127}$"
_SERVICE_NAME = r"^[A-Za-z0-9][A-Za-z0-9@_.:-]{0,127}$"
_CPU_QUOTA = r"^(?:[0-9]{1,4}%|infinity)$"
_MEMORY_MAX = r"^(?:[0-9]+[KMGT](?:iB)?|infinity)$"
_CONTROL_CHARACTERS = frozenset(chr(code) for code in range(32)) | {"\x7f"}
_PROFILE_PATH_CODES = {
    OPERATOR_PATH_MALFORMED: OPERATOR_PROFILE_PATH_MALFORMED,
    OPERATOR_PATH_TRAVERSAL: OPERATOR_PROFILE_PATH_TRAVERSAL,
    OPERATOR_PATH_OUTSIDE_WORKSPACE_ROOT: OPERATOR_PROFILE_PATH_OUTSIDE_WORKSPACE_ROOT,
}

#: The hard ceiling for one entry window, per independent layer template.
OPERATOR_LAYER_MAX_WINDOW_SECONDS: dict[int, int] = {
    0: 2 * 60 * 60,
    1: 2 * 60 * 60,
    2: 60 * 60,
    3: 30 * 60,
}


class OperatorPathError(ValueError):
    """A path that is empty, malformed, traversing or outside the workspace root."""

    def __init__(self, code: str, path: str) -> None:
        self.code = code
        self.path = path
        super().__init__(f"{code}:{path}")


class OperatorProfileError(ValueError):
    """One or more generic profile violations. ``violations`` are stable codes."""

    def __init__(self, violations: Sequence[str]) -> None:
        self.violations = tuple(dict.fromkeys(str(item) for item in violations))
        super().__init__(
            "operator profile is invalid: " + ("; ".join(self.violations) or "unknown violation")
        )


def _enum_value(value: Any) -> str:
    """Return the wire value of an enum member (``str(StrEnum)`` is not portable)."""

    return str(getattr(value, "value", value))


def _path_parts(value: str) -> tuple[bool, list[str]]:
    """Split a strict POSIX path. No ``.``, ``..``, empty segments, control chars or backslashes."""

    if not isinstance(value, str) or not value or value != value.strip():
        raise OperatorPathError(OPERATOR_PATH_MALFORMED, str(value))
    if "\\" in value or any(character in _CONTROL_CHARACTERS for character in value):
        raise OperatorPathError(OPERATOR_PATH_MALFORMED, value)
    raw = value[:-1] if value.endswith("/") and value != "/" else value
    if raw == "/":
        return True, []
    absolute = raw.startswith("/")
    body = raw[1:] if absolute else raw
    if not body:
        raise OperatorPathError(OPERATOR_PATH_MALFORMED, value)
    parts = body.split("/")
    if any(part == "" for part in parts):
        raise OperatorPathError(OPERATOR_PATH_MALFORMED, value)
    if any(part in (".", "..") for part in parts):
        raise OperatorPathError(OPERATOR_PATH_TRAVERSAL, value)
    return absolute, parts


def _join_path(absolute: bool, parts: Sequence[str]) -> str:
    body = "/".join(parts)
    return "/" + body if absolute else body


def _normalize_workspace_root(value: str) -> str:
    absolute, parts = _path_parts(value)
    if not absolute or not parts:
        raise OperatorPathError(OPERATOR_PATH_MALFORMED, value)
    return _join_path(True, parts)


def _normalize_declared_path(value: str) -> str:
    absolute, parts = _path_parts(value)
    return _join_path(absolute, parts)


def _profile_path(value: str) -> str:
    try:
        normalized = _normalize_declared_path(value)
    except OperatorPathError as exc:
        code = _PROFILE_PATH_CODES.get(exc.code, OPERATOR_PROFILE_PATH_MALFORMED)
        raise ValueError(f"{code}:{exc.path}") from exc
    if normalized == "/":
        raise ValueError(f"{OPERATOR_PROFILE_PATH_MALFORMED}:{value}")
    return normalized


def _profile_workspace_root(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return _normalize_workspace_root(value)
    except OperatorPathError as exc:
        raise ValueError(f"{OPERATOR_PROFILE_WORKSPACE_ROOT_INVALID}:{exc.path}") from exc


def operator_absolute_path(workspace_root: str, path: str) -> PurePosixPath:
    """Resolve ``path`` (relative or absolute) and require it inside ``workspace_root``.

    Relative paths resolve against the workspace root. Absolute paths must be the root itself or
    a descendant. The function raises :class:`OperatorPathError` with a stable code; it never
    normalises ``..`` away, so a traversal attempt is reported instead of silently contained.
    """

    root = PurePosixPath(_normalize_workspace_root(workspace_root))
    absolute, parts = _path_parts(path)
    candidate = PurePosixPath(_join_path(True, parts)) if absolute else root.joinpath(*parts)
    if candidate == root or root in candidate.parents:
        return candidate
    raise OperatorPathError(OPERATOR_PATH_OUTSIDE_WORKSPACE_ROOT, path)


def operator_path_within(workspace_root: str, path: str) -> bool:
    """Whether ``path`` resolves inside ``workspace_root``; malformed input is simply not within."""

    try:
        operator_absolute_path(workspace_root, path)
    except OperatorPathError:
        return False
    return True


def _profile_bulk_path(workspace_root: str, value: str) -> str:
    """One git-excluded bulk path, normalised relative to the workspace root."""

    try:
        absolute = operator_absolute_path(workspace_root, value)
    except OperatorPathError as exc:
        code = _PROFILE_PATH_CODES.get(exc.code, OPERATOR_PROFILE_PATH_MALFORMED)
        raise ValueError(f"{code}:{exc.path}") from exc
    root = PurePosixPath(_normalize_workspace_root(workspace_root))
    if absolute == root:
        raise ValueError(f"{OPERATOR_PROFILE_PATH_MALFORMED}:{value}")
    return absolute.relative_to(root).as_posix()


class OperatorLayer(IntEnum):
    """One independent UNIX identity template per agent.

    Layers are independent identity templates, never cumulative levels of power: each number
    names a separate identity and its real access comes from its groups, ACLs and delegated
    privileges.
    """

    OBSERVE = 0
    WORK = 1
    SERVICES = 2
    ADMINISTRATION = 3

    @property
    def label(self) -> str:
        """The plain layer name: ``observe``, ``work``, ``services`` or ``administration``."""

        return _LAYER_NAMES[int(self)]


_LAYER_NAMES: dict[int, str] = {
    0: "observe",
    1: "work",
    2: "services",
    3: "administration",
}
_LAYER_BY_NAME: dict[str, OperatorLayer] = {
    name: OperatorLayer(number) for number, name in _LAYER_NAMES.items()
}
_LAYER_BY_NAME.update(
    {
        "observe": OperatorLayer.OBSERVE,
        "ro": OperatorLayer.OBSERVE,
        "work": OperatorLayer.WORK,
        "rw": OperatorLayer.WORK,
        "services": OperatorLayer.SERVICES,
        "ops": OperatorLayer.SERVICES,
        "administration": OperatorLayer.ADMINISTRATION,
        "admin": OperatorLayer.ADMINISTRATION,
        "root": OperatorLayer.ADMINISTRATION,
    }
)


def normalize_operator_layer(value: Any) -> OperatorLayer:
    """Return the layer for an int, a numeric string or a layer name; raise ``ValueError`` else."""

    if isinstance(value, OperatorLayer):
        return value
    if isinstance(value, bool):
        raise ValueError(f"{OPERATOR_PROFILE_INVALID_LAYER}:{value}")
    if isinstance(value, int) and 0 <= value <= 3:
        return OperatorLayer(value)
    if isinstance(value, str):
        text = value.strip().casefold()
        if text in _LAYER_BY_NAME:
            return _LAYER_BY_NAME[text]
        if text.isdigit() and 0 <= int(text) <= 3:
            return OperatorLayer(int(text))
        if text.startswith("layer") and text[5:].strip().isdigit():
            number = int(text[5:].strip())
            if 0 <= number <= 3:
                return OperatorLayer(number)
    raise ValueError(f"{OPERATOR_PROFILE_INVALID_LAYER}:{value}")


def operator_layer_name(layer: Any) -> str:
    """The plain name of a layer (``observe``/``work``/``services``/``administration``)."""

    return _LAYER_NAMES[int(normalize_operator_layer(layer))]


def _coerce_layer(value: Any) -> Any:
    try:
        return normalize_operator_layer(value)
    except ValueError as exc:
        raise ValueError(str(exc)) from exc


#: A layer as declared in JSON: ``0``..``3`` or its plain name.
OperatorLayerValue = Annotated[OperatorLayer, BeforeValidator(_coerce_layer)]


# Default per-layer limits/windows, used when a profile declares no config for a layer.
_DEFAULT_LAYER_SPECS: dict[int, tuple[str, str, int, int, int]] = {
    0: ("100%", "512M", 256, 3600, 7200),
    1: ("100%", "1G", 512, 3600, 7200),
    2: ("150%", "1G", 512, 1800, 3600),
    3: ("200%", "2G", 1024, 900, 1800),
}


class OperatorTransport(str, Enum):
    """How the plugin reaches the server. The Host never branches on this value."""

    SSH = "ssh"
    SSM = "ssm"


class OperatorLayerConfig(BaseModel):
    """Resource limits and the entry window for one independent layer template.

    ``cpu_quota`` is a systemd ``CPUQuota`` value (``50%``, ``200%`` or ``infinity``),
    ``memory_max`` a systemd ``MemoryMax`` value (``512M``, ``1G`` or ``infinity``) and
    ``tasks_max`` the systemd ``TasksMax`` count. The window defaults/maxima are seconds; a
    profile may never declare a maximum above the layer ceiling (layers 0/1 at most 2 h, layer 2
    at most 1 h, layer 3 at most 30 min). Each layer is validated independently.
    """

    layer: OperatorLayerValue
    cpu_quota: str = Field(..., pattern=_CPU_QUOTA)
    memory_max: str = Field(..., pattern=_MEMORY_MAX)
    tasks_max: int = Field(..., ge=1, le=1_000_000)
    window_default_seconds: int = Field(..., ge=1, le=2 * 60 * 60)
    window_max_seconds: int = Field(..., ge=1, le=2 * 60 * 60)

    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def _validate_window(self) -> "OperatorLayerConfig":
        layer = int(self.layer)
        ceiling = OPERATOR_LAYER_MAX_WINDOW_SECONDS[layer]
        if self.window_max_seconds > ceiling:
            raise ValueError(
                f"{OPERATOR_PROFILE_INVALID_LAYER_WINDOW}:{layer}:max_exceeds_ceiling"
            )
        if self.window_default_seconds > self.window_max_seconds:
            raise ValueError(
                f"{OPERATOR_PROFILE_INVALID_LAYER_WINDOW}:{layer}:default_exceeds_max"
            )
        return self


def _default_layer_config(layer: Any) -> OperatorLayerConfig:
    resolved = normalize_operator_layer(layer)
    cpu_quota, memory_max, tasks_max, window_default, window_max = _DEFAULT_LAYER_SPECS[
        int(resolved)
    ]
    return OperatorLayerConfig(
        layer=resolved,
        cpu_quota=cpu_quota,
        memory_max=memory_max,
        tasks_max=tasks_max,
        window_default_seconds=window_default,
        window_max_seconds=window_max,
    )


def operator_window_seconds(
    profile: OperatorProfile | Mapping[str, Any],
    layer: Any,
    requested: int | None = None,
) -> int:
    """Resolve one entry duration against a profile's layer window default/maximum."""

    model = (
        profile
        if isinstance(profile, OperatorProfile)
        else OperatorProfile.model_validate(profile)
    )
    return model.window_seconds(layer, requested)


class OperatorRole(str, Enum):
    """The fixed consumer's roles. Each maps to an existing manifest capability."""

    OPEN = "open"
    READ = "read"
    WRITE = "write"
    EXEC = "exec"
    CLOSE = "close"
    ROLLBACK = "rollback"
    RECONCILE = "reconcile"
    STATUS = "status"
    ELEVATE = "elevate"
    REVOKE = "revoke"
    LIST = "list"
    DELETE = "delete"


class OperatorRoleMap(BaseModel):
    """The fixed consumer's role map. Every value names a declared manifest capability."""

    open: str = Field(..., pattern=_CAPABILITY_ID)
    read: str = Field(..., pattern=_CAPABILITY_ID)
    write: str = Field(..., pattern=_CAPABILITY_ID)
    exec: str = Field(..., pattern=_CAPABILITY_ID)
    close: str = Field(..., pattern=_CAPABILITY_ID)
    rollback: str = Field(..., pattern=_CAPABILITY_ID)
    reconcile: str = Field(..., pattern=_CAPABILITY_ID)
    status: str = Field(..., pattern=_CAPABILITY_ID)
    elevate: str | None = Field(default=None, pattern=_CAPABILITY_ID)
    revoke: str | None = Field(default=None, pattern=_CAPABILITY_ID)
    list: str | None = Field(default=None, pattern=_CAPABILITY_ID)
    delete: str | None = Field(default=None, pattern=_CAPABILITY_ID)

    model_config = {"extra": "forbid"}


class OperatorSettingsSlot(str, Enum):
    """The closed store-value slots a manifest profile may declare.

    A slot is a promise that the installed profile is a template for one owner-edited value.
    ``bind_operator_profile`` fills it from the plugin settings; the unbound value only has to be a
    valid shape so the manifest can be validated before it is installed.
    """

    WORKSPACE_ROOT = "workspace_root"
    SITE_URLS = "site_urls"
    SERVICE = "service"
    LOG_PATH = "log_path"


class OperatorUrlStatusCheck(BaseModel):
    """One origin URL that must answer one of ``expected_codes`` after close."""

    id: str = Field(..., pattern=_SMOKE_ID)
    kind: Literal["url_status"]
    url: str
    expected_codes: list[int] = Field(..., min_length=1, max_length=10)

    model_config = {"extra": "forbid"}

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        if len(value) > 2_048 or any(ch in _CONTROL_CHARACTERS for ch in value):
            raise ValueError("smoke check url is malformed")
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("smoke check url must be an absolute http(s) URL")
        if parsed.username or parsed.password:
            raise ValueError("smoke check url must not carry credentials")
        return value

    @field_validator("expected_codes")
    @classmethod
    def _validate_codes(cls, value: list[int]) -> list[int]:
        if len(value) != len(set(value)):
            raise ValueError("expected_codes must not contain duplicates")
        if any(code < 100 or code > 599 for code in value):
            raise ValueError("expected_codes must be HTTP status codes")
        return value


class OperatorLogNoNewPatternCheck(BaseModel):
    """A log file that must show no new match of ``pattern`` since the baseline.

    ``path`` may be relative to the optional workspace root or an absolute path anywhere the
    layer user (or its group) can read; the layer, not the profile, decides whether the read
    succeeds.
    """

    id: str = Field(..., pattern=_SMOKE_ID)
    kind: Literal["log_no_new_pattern"]
    path: str
    pattern: str

    model_config = {"extra": "forbid"}

    @field_validator("path")
    @classmethod
    def _validate_path(cls, value: str) -> str:
        return _profile_path(value)

    @field_validator("pattern")
    @classmethod
    def _validate_pattern(cls, value: str) -> str:
        if not value.strip() or len(value) > 500:
            raise ValueError("smoke check pattern must contain from 1 to 500 characters")
        if any(character in _CONTROL_CHARACTERS for character in value):
            raise ValueError("smoke check pattern must not contain control characters")
        return value


class OperatorServiceActiveCheck(BaseModel):
    """A service that must be active after close."""

    id: str = Field(..., pattern=_SMOKE_ID)
    kind: Literal["service_active"]
    service: str = Field(..., pattern=_SERVICE_NAME)

    model_config = {"extra": "forbid"}


#: Typed smoke checks, discriminated by ``kind``.
OperatorSmokeCheck = Annotated[
    Union[
        OperatorUrlStatusCheck,
        OperatorLogNoNewPatternCheck,
        OperatorServiceActiveCheck,
    ],
    Field(discriminator="kind"),
]


class OperatorProfile(BaseModel):
    """One declared UNIX server in a plugin manifest.

    The profile is the ceiling the store grant is approved against. It declares the optional
    workspace root and git-excluded bulk paths, the layer-2 services, optional smoke checks,
    per-layer resource limits and windows, and the supported layers. It declares **no** paths an
    entry may touch, **no** commands it may run and **no** application or database stack: the
    layer's UNIX identity is the permission. Utilities without a workspace leave
    ``workspace_root`` as ``None`` and use shell/files as the selected UNIX identity without global
    changes. The Host stores :meth:`fingerprint`; a profile change makes the grant stale until
    re-approved.
    """

    id: str = Field(..., pattern=_PROFILE_ID_RE)
    #: Business domain of the changes (a known root or a provider subdomain).
    domain_ref: str
    transports: list[OperatorTransport] = Field(..., min_length=1)
    #: Optional absolute non-root POSIX workspace root; ``None`` for utilities without one.
    workspace_root: str | None = None
    #: Store values the installed profile declares as owner-edited settings. The declared values
    #: remain shape templates; ``bind_operator_profile`` fills them from settings.
    settings_slots: list[OperatorSettingsSlot] = Field(default_factory=list)
    #: Paths inside the workspace tree excluded from git (uploads, caches): relative to
    #: ``workspace_root`` once validated.
    bulk_paths: list[str] = Field(default_factory=list, max_length=64)
    #: Services whose configuration layer 2 owns and may validate/reload.
    layer2_services: list[str] = Field(default_factory=list, max_length=32)
    smoke_checks: list[OperatorSmokeCheck] = Field(default_factory=list)
    #: The layers this profile supports, e.g. ``[0, 1]``; each is an independent identity template.
    supported_layers: list[OperatorLayerValue] = Field(..., min_length=1, max_length=4)
    #: Per-layer resource limits and windows; a supported layer without an entry uses the SDK
    #: defaults (see :meth:`layer_config`).
    layer_configs: list[OperatorLayerConfig] = Field(default_factory=list, max_length=4)
    roles: OperatorRoleMap

    model_config = {"extra": "forbid"}

    @field_validator("domain_ref")
    @classmethod
    def _validate_domain_ref(cls, value: str) -> str:
        if not is_valid_domain(value):
            raise ValueError(f"{OPERATOR_PROFILE_INVALID_DOMAIN_REF}:{value}")
        return value

    @field_validator("workspace_root")
    @classmethod
    def _validate_workspace_root(cls, value: str | None) -> str | None:
        return _profile_workspace_root(value)

    @field_validator("bulk_paths")
    @classmethod
    def _validate_bulk_paths(cls, value: list[str]) -> list[str]:
        # Shape only here; containment against workspace_root is a cross-field check below
        # because a settings slot can replace the root after validation of this field.
        return [_profile_path(item) for item in value]

    @field_validator("layer2_services")
    @classmethod
    def _validate_services(cls, value: list[str]) -> list[str]:
        return [str(item).strip() for item in value]

    @model_validator(mode="after")
    def _validate_profile(self) -> "OperatorProfile":
        violations: list[str] = []

        transports = [_enum_value(item) for item in self.transports]
        duplicates = sorted({item for item in transports if transports.count(item) > 1})
        violations.extend(
            f"{OPERATOR_PROFILE_DUPLICATE_TRANSPORT}:{item}" for item in duplicates
        )

        settings_slots = [_enum_value(item) for item in self.settings_slots]
        duplicates = sorted(
            {item for item in settings_slots if settings_slots.count(item) > 1}
        )
        violations.extend(
            f"{OPERATOR_PROFILE_DUPLICATE_SETTINGS_SLOT}:{item}" for item in duplicates
        )

        layers = [int(item) for item in self.supported_layers]
        duplicates = sorted({item for item in layers if layers.count(item) > 1})
        violations.extend(f"{OPERATOR_PROFILE_DUPLICATE_LAYER}:{item}" for item in duplicates)

        configured = [int(item.layer) for item in self.layer_configs]
        duplicates = sorted({item for item in configured if configured.count(item) > 1})
        violations.extend(
            f"{OPERATOR_PROFILE_DUPLICATE_LAYER_CONFIG}:{item}" for item in duplicates
        )
        for layer in sorted(set(configured) - set(layers)):
            violations.append(f"{OPERATOR_PROFILE_LAYER_CONFIG_UNSUPPORTED}:{layer}")

        services = list(self.layer2_services)
        duplicates = sorted({item for item in services if services.count(item) > 1})
        violations.extend(
            f"{OPERATOR_PROFILE_DUPLICATE_LAYER2_SERVICE}:{item}" for item in duplicates
        )

        smoke_ids = [item.id for item in self.smoke_checks]
        duplicates = sorted({item for item in smoke_ids if smoke_ids.count(item) > 1})
        violations.extend(
            f"{OPERATOR_PROFILE_DUPLICATE_SMOKE_CHECK_ID}:{item}" for item in duplicates
        )

        normalized_bulk: list[str] = []
        for item in self.bulk_paths:
            if self.workspace_root is None:
                violations.append(
                    f"{OPERATOR_PROFILE_PATH_OUTSIDE_WORKSPACE_ROOT}:{item}"
                )
                continue
            try:
                normalized_bulk.append(_profile_bulk_path(self.workspace_root, item))
            except ValueError as exc:
                violations.append(str(exc))
        duplicates = sorted(
            {item for item in normalized_bulk if normalized_bulk.count(item) > 1}
        )
        violations.extend(
            f"{OPERATOR_PROFILE_DUPLICATE_BULK_PATH}:{item}" for item in duplicates
        )
        if not violations:
            self.bulk_paths = normalized_bulk

        declared_slots = {str(item) for item in settings_slots}
        if "site_urls" in declared_slots and not any(
            isinstance(item, OperatorUrlStatusCheck) for item in self.smoke_checks
        ):
            violations.append(f"{OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED}:site_urls")
        if "service" in declared_slots and not any(
            isinstance(item, OperatorServiceActiveCheck) for item in self.smoke_checks
        ):
            violations.append(f"{OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED}:service")
        # ``log_path`` is deliberately not required here: binding it to ``None`` is the
        # documented way to disable the log check for a store without that log.

        if violations:
            raise ValueError("; ".join(dict.fromkeys(violations)))
        return self

    def supports_layer(self, layer: Any) -> bool:
        """Whether this profile supports ``layer`` (int, numeric string or layer name)."""

        try:
            resolved = normalize_operator_layer(layer)
        except ValueError:
            return False
        return int(resolved) in {int(item) for item in self.supported_layers}

    def layer_config(self, layer: Any) -> OperatorLayerConfig:
        """The declared limits/window for ``layer``, or the SDK default when none is declared."""

        resolved = normalize_operator_layer(layer)
        for item in self.layer_configs:
            if int(item.layer) == int(resolved):
                return item
        return _default_layer_config(resolved)

    def window_seconds(self, layer: Any, requested: int | None = None) -> int:
        """Resolve an entry duration for ``layer`` against this profile's window limits.

        ``requested`` is the optional model input. When omitted the layer default applies; when
        supplied it must be a positive integer no greater than the declared layer maximum.
        """

        resolved = normalize_operator_layer(layer)
        if not self.supports_layer(resolved):
            raise ValueError(f"{OPERATOR_LAYER_NOT_GRANTED}:{int(resolved)}")
        config = self.layer_config(resolved)
        if requested is None:
            return config.window_default_seconds
        if isinstance(requested, bool) or not isinstance(requested, int):
            raise ValueError(f"{OPERATOR_ENTRY_INVALID_WINDOW}:{int(resolved)}")
        if requested < 1 or requested > config.window_max_seconds:
            raise ValueError(f"{OPERATOR_ENTRY_INVALID_WINDOW}:{int(resolved)}")
        return requested

    def fingerprint(self) -> str:
        """Stable SHA-256 of the declared profile, used by the Host's grant comparison."""

        payload = _canonical_profile_payload(self)
        raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()

    def structural_fingerprint(self) -> str:
        """SHA-256 of the structure, with every declared settings slot replaced by a marker."""

        return structural_fingerprint(self)

    def bound_fingerprint(self) -> str:
        """SHA-256 of the profile including the store values bound into it."""

        return bound_fingerprint(self)


def _capability_map(
    capabilities: Mapping[str, Any] | Collection[str] | None,
) -> dict[str, Any] | None:
    if capabilities is None:
        return None
    if isinstance(capabilities, Mapping):
        return {str(key): value for key, value in capabilities.items()}
    return {str(item): None for item in capabilities}


def _capability_audience(capability: Any) -> set[str]:
    if capability is None:
        return set()
    if isinstance(capability, Mapping):
        requirements = capability.get("requirements") or {}
        audience = requirements.get("audience") if isinstance(requirements, Mapping) else None
        return {str(item) for item in (audience or ())}
    requirements = getattr(capability, "requirements", None)
    audience = getattr(requirements, "audience", None) or ()
    return {str(item) for item in audience}


def _extract_codes(error: ValidationError, pattern: re.Pattern[str], fallback: str) -> list[str]:
    codes: list[str] = []
    for item in error.errors():
        message = str(item.get("msg") or "")
        found = pattern.findall(message)
        if found:
            codes.extend(found)
        else:
            location = ".".join(str(part) for part in item.get("loc") or ()) or "<root>"
            codes.append(f"{fallback}:{location}")
    return list(dict.fromkeys(codes))


def check_operator_profile(
    profile: OperatorProfile | Mapping[str, Any],
    *,
    capabilities: Mapping[str, Any] | Collection[str] | None = None,
) -> list[str]:
    """Return stable ``OPERATOR_PROFILE_*`` violations; an empty list means the profile conforms.

    Structural and cross-field checks are enforced by :class:`OperatorProfile` itself. When
    ``capabilities`` is supplied (a mapping of capability id to descriptor, or only a collection of
    ids), every role target must exist and must not be offered to ``public_customer``.
    """

    if isinstance(profile, OperatorProfile):
        model = profile
    else:
        try:
            model = OperatorProfile.model_validate(profile)
        except ValidationError as exc:
            return _extract_codes(exc, _PROFILE_VIOLATION_RE, OPERATOR_PROFILE_MALFORMED)

    capability_map = _capability_map(capabilities)
    if capability_map is None:
        return []

    violations: list[str] = []
    for role, capability_id in model.roles.model_dump(exclude_none=True).items():
        if capability_id not in capability_map:
            violations.append(
                f"{OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY}:{role}:{capability_id}"
            )
            continue
        if "public_customer" in _capability_audience(capability_map[capability_id]):
            violations.append(
                f"{OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE}:{role}:{capability_id}"
            )
    return violations


def check_operator_profiles(
    profiles: Sequence[OperatorProfile | Mapping[str, Any]],
    *,
    capabilities: Mapping[str, Any] | Collection[str] | None = None,
) -> list[str]:
    """Validate a manifest's whole ``operator_profiles`` list with one generic mechanism."""

    violations: list[str] = []
    seen: set[str] = set()
    for item in profiles:
        item_codes: list[str] = []
        if isinstance(item, OperatorProfile):
            model: OperatorProfile | None = item
        else:
            try:
                model = OperatorProfile.model_validate(item)
            except ValidationError as exc:
                model = None
                item_codes = _extract_codes(
                    exc, _PROFILE_VIOLATION_RE, OPERATOR_PROFILE_MALFORMED
                )
        if model is not None:
            if model.id in seen:
                item_codes.append(f"{OPERATOR_PROFILE_DUPLICATE_ID}:{model.id}")
            seen.add(model.id)
            item_codes.extend(check_operator_profile(model, capabilities=capabilities))
        violations.extend(item_codes)
    return list(dict.fromkeys(violations))


def assert_operator_profiles(
    profiles: Sequence[OperatorProfile | Mapping[str, Any]],
    *,
    capabilities: Mapping[str, Any] | Collection[str] | None = None,
) -> None:
    """Raise :class:`OperatorProfileError` naming every violation."""

    violations = check_operator_profiles(profiles, capabilities=capabilities)
    if violations:
        raise OperatorProfileError(violations)


# -------------------------------------------------------------------------------------------------
# Settings slots, binding and the two fingerprints.
# -------------------------------------------------------------------------------------------------

_SETTINGS_MARKER = "__nutria_settings__"


class OperatorProfileBindingError(ValueError):
    """A settings mapping cannot be bound to a profile. ``violations`` are stable codes."""

    def __init__(self, violations: Sequence[str]) -> None:
        self.violations = tuple(dict.fromkeys(str(item) for item in violations))
        super().__init__(
            "operator profile binding failed: "
            + ("; ".join(self.violations) or OPERATOR_PROFILE_BINDING_INVALID)
        )


def _binding_error(slot: str, *, missing: bool = False) -> OperatorProfileBindingError:
    code = OPERATOR_PROFILE_BINDING_MISSING if missing else OPERATOR_PROFILE_BINDING_INVALID
    return OperatorProfileBindingError([f"{code}:{slot}"])


def _settings_text(settings: Mapping[str, Any], slot: str) -> str:
    if slot not in settings:
        raise _binding_error(slot, missing=True)
    value = settings.get(slot)
    if not isinstance(value, str):
        raise _binding_error(slot)
    text = value.strip()
    if not text:
        raise _binding_error(slot)
    return text


def _settings_workspace_root(settings: Mapping[str, Any]) -> str | None:
    slot = OperatorSettingsSlot.WORKSPACE_ROOT.value
    if slot not in settings:
        raise _binding_error(slot, missing=True)
    value = settings.get(slot)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _binding_error(slot)
    text = value.strip()
    if not text:
        raise _binding_error(slot)
    try:
        return _normalize_workspace_root(text)
    except OperatorPathError as exc:
        raise _binding_error(slot) from exc


def _validate_settings_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text or len(text) > 2_048 or any(ch in _CONTROL_CHARACTERS for ch in text):
        raise ValueError("url")
    parsed = urlparse(text)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("url")
    if parsed.username or parsed.password:
        raise ValueError("url")
    return text


def _settings_site_urls(settings: Mapping[str, Any]) -> list[str]:
    slot = OperatorSettingsSlot.SITE_URLS.value
    if slot not in settings:
        raise _binding_error(slot, missing=True)
    value = settings.get(slot)
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise _binding_error(slot)
    if not 1 <= len(value) <= 20:
        raise _binding_error(slot)
    urls: list[str] = []
    try:
        for item in value:
            url = _validate_settings_url(item)
            if url in urls:
                raise ValueError("duplicate")
            urls.append(url)
    except ValueError as exc:
        raise _binding_error(slot) from exc
    return urls


def _settings_service(settings: Mapping[str, Any]) -> str:
    slot = OperatorSettingsSlot.SERVICE.value
    text = _settings_text(settings, slot)
    if not re.fullmatch(_SERVICE_NAME, text):
        raise _binding_error(slot)
    return text


def _settings_log_path(settings: Mapping[str, Any]) -> str | None:
    slot = OperatorSettingsSlot.LOG_PATH.value
    if slot not in settings:
        raise _binding_error(slot, missing=True)
    value = settings.get(slot)
    if value is None:
        return None
    if not isinstance(value, str):
        raise _binding_error(slot)
    text = value.strip()
    if not text:
        return None
    try:
        return _profile_path(text)
    except ValueError as exc:
        raise _binding_error(slot) from exc


def _url_check_id(url: str, index: int, seen: set[str]) -> str:
    """Stable, readable smoke-check id for one configured origin URL."""

    slug = re.sub(r"[^a-z0-9]+", "-", urlparse(url).path.casefold()).strip("-") or "home"
    if not slug[0].isalpha():
        slug = f"url-{slug}"
    base = f"{slug[:52].strip('-')}-status"
    candidate = base
    suffix = 2
    while candidate in seen:
        candidate = f"{base[:55].rstrip('-')}-{suffix}"
        suffix += 1
    seen.add(candidate)
    return candidate


def bind_operator_profile(
    profile: OperatorProfile | Mapping[str, Any],
    settings: Mapping[str, Any],
) -> OperatorProfile:
    """Bind one declared settings-slotted profile to the owner's store values.

    The manifest stays a shape template; this is the single SDK boundary that turns it into a
    runtime profile. ``settings`` carries the declared slot names:

    ``workspace_root`` (an absolute non-root path, or ``None`` for a utility without a workspace),
    ``site_urls`` (1-20 absolute http(s) URLs), ``service`` (systemd unit) and ``log_path`` (a log
    path relative to the root or absolute, or ``None`` to disable the log smoke check).

    Every bound result is validated by :class:`OperatorProfile`; no caller may bypass a validator.
    A missing or malformed slot raises :class:`OperatorProfileBindingError` with stable codes.
    """

    if isinstance(profile, OperatorProfile):
        model = profile
    else:
        try:
            model = OperatorProfile.model_validate(profile)
        except ValidationError as exc:
            raise OperatorProfileBindingError(
                _extract_codes(exc, _PROFILE_VIOLATION_RE, OPERATOR_PROFILE_MALFORMED)
            ) from exc

    slots = {_enum_value(item) for item in model.settings_slots}
    if not slots:
        return OperatorProfile.model_validate(model.model_dump(mode="json"))

    if not isinstance(settings, Mapping):
        raise OperatorProfileBindingError([OPERATOR_PROFILE_BINDING_INVALID])

    data = model.model_dump(mode="json")
    if OperatorSettingsSlot.WORKSPACE_ROOT.value in slots:
        data["workspace_root"] = _settings_workspace_root(settings)

    checks: list[dict[str, Any]] = list(data.get("smoke_checks") or ())
    if OperatorSettingsSlot.SITE_URLS.value in slots:
        templates = [item for item in checks if item.get("kind") == "url_status"]
        if len(templates) != 1:
            raise _binding_error(OperatorSettingsSlot.SITE_URLS.value)
        template = templates[0]
        generated_checks: list[dict[str, Any]] = []
        seen: set[str] = set()
        for index, url in enumerate(_settings_site_urls(settings)):
            generated = dict(template)
            generated["id"] = _url_check_id(url, index, seen)
            generated["url"] = url
            generated_checks.append(generated)
        bound_checks: list[dict[str, Any]] = []
        for item in checks:
            if item.get("kind") == "url_status":
                if item is template:
                    bound_checks.extend(generated_checks)
                continue
            bound_checks.append(item)
        checks = bound_checks

    if OperatorSettingsSlot.SERVICE.value in slots:
        service = _settings_service(settings)
        for item in checks:
            if item.get("kind") == "service_active":
                item["service"] = service

    if OperatorSettingsSlot.LOG_PATH.value in slots:
        log_path = _settings_log_path(settings)
        if log_path is None:
            checks = [
                item for item in checks if item.get("kind") != "log_no_new_pattern"
            ]
        else:
            for item in checks:
                if item.get("kind") == "log_no_new_pattern":
                    item["path"] = log_path

    data["smoke_checks"] = checks
    try:
        return OperatorProfile.model_validate(data)
    except ValidationError as exc:
        raise OperatorProfileBindingError(
            _extract_codes(exc, _PROFILE_VIOLATION_RE, OPERATOR_PROFILE_BINDING_INVALID)
        ) from exc


def _canonical_profile_payload(profile: OperatorProfile) -> dict[str, Any]:
    data = profile.model_dump(mode="json", exclude_none=True)
    if not data.get("settings_slots"):
        data.pop("settings_slots", None)
    return data


def _structural_payload(profile: OperatorProfile) -> dict[str, Any]:
    data = _canonical_profile_payload(profile)
    slots = {_enum_value(item) for item in profile.settings_slots}
    if not slots:
        return data
    if OperatorSettingsSlot.WORKSPACE_ROOT.value in slots:
        data["workspace_root"] = f"/{_SETTINGS_MARKER}/workspace_root"

    checks: list[dict[str, Any]] = list(data.get("smoke_checks") or ())
    if OperatorSettingsSlot.SITE_URLS.value in slots:
        templates = [item for item in checks if item.get("kind") == "url_status"]
        checks = [item for item in checks if item.get("kind") != "url_status"]
        if templates:
            codes = sorted({int(code) for code in templates[0].get("expected_codes") or ()})
            checks.append(
                {
                    "kind": "url_status",
                    "settings_slot": "site_urls",
                    "expected_codes": codes,
                }
            )
    if OperatorSettingsSlot.SERVICE.value in slots:
        for item in checks:
            if item.get("kind") == "service_active":
                item["service"] = f"{_SETTINGS_MARKER}_service"
    if OperatorSettingsSlot.LOG_PATH.value in slots:
        for item in checks:
            if item.get("kind") == "log_no_new_pattern":
                item["path"] = f"/{_SETTINGS_MARKER}/log_path"
    data["smoke_checks"] = checks
    return data


def structural_fingerprint(profile: OperatorProfile | Mapping[str, Any]) -> str:
    """SHA-256 of the profile structure, independent of the owner's settings values.

    A settings slot is replaced by a stable marker (and the configured URL count collapses to one
    marker with the same expected codes), so editing a store value never makes an approved grant
    look like a different profile. Any structural change still produces a new fingerprint.
    """

    model = (
        profile
        if isinstance(profile, OperatorProfile)
        else OperatorProfile.model_validate(profile)
    )
    payload = _structural_payload(model)
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def bound_fingerprint(profile: OperatorProfile | Mapping[str, Any]) -> str:
    """SHA-256 of the profile including every bound store value."""

    model = (
        profile
        if isinstance(profile, OperatorProfile)
        else OperatorProfile.model_validate(profile)
    )
    return model.fingerprint()


# -------------------------------------------------------------------------------------------------
# Session facts.
# -------------------------------------------------------------------------------------------------

SessionVerificationState = Literal["verified", "mismatch", "unavailable"]


class SessionFileCounts(BaseModel):
    """How many files the entry created, modified and deleted."""

    created: int = Field(default=0, ge=0)
    modified: int = Field(default=0, ge=0)
    deleted: int = Field(default=0, ge=0)

    model_config = {"extra": "forbid"}


class SessionCheckResult(BaseModel):
    """The outcome of one profile smoke check at close."""

    check_id: str = Field(..., pattern=_SMOKE_ID)
    state: SessionVerificationState
    #: Model-safe text; never a secret and never raw command output.
    detail: str | None = Field(default=None, max_length=500)

    model_config = {"extra": "forbid"}


class SessionVerification(BaseModel):
    """Overall verification plus one result per check.

    The overall state is derived, not chosen: any mismatch is ``mismatch``, otherwise any
    unavailable check (or no check at all) is ``unavailable``, otherwise ``verified``.
    """

    state: SessionVerificationState
    checks: list[SessionCheckResult] = Field(default_factory=list)

    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def _validate_verification(self) -> "SessionVerification":
        ids = [item.check_id for item in self.checks]
        duplicates = sorted({item for item in ids if ids.count(item) > 1})
        if duplicates:
            raise ValueError(f"{SESSION_FACTS_DUPLICATE_CHECK}:{duplicates[0]}")
        states = [str(item.state) for item in self.checks]
        if "mismatch" in states:
            expected = "mismatch"
        elif "unavailable" in states or not states:
            expected = "unavailable"
        else:
            expected = "verified"
        if str(self.state) != expected:
            raise ValueError(
                f"{SESSION_FACTS_VERIFICATION_INCOHERENT}:{self.state}:{expected}"
            )
        return self


class SessionRollback(BaseModel):
    """A rollback entry's own commit and the entry whose commit it reverted."""

    commit_sha: str
    of_entry_ref: str
    automatic: bool = False

    model_config = {"extra": "forbid"}

    @field_validator("commit_sha")
    @classmethod
    def _validate_commit(cls, value: str) -> str:
        if not _SHA_RE.fullmatch(value):
            raise ValueError("rollback commit_sha must be a lowercase git object id")
        return value

    @field_validator("of_entry_ref")
    @classmethod
    def _validate_entry_ref(cls, value: str) -> str:
        if not _ENTRY_REF_RE.fullmatch(value):
            raise ValueError("rollback of_entry_ref must be a stable opaque reference")
        return value


class SessionFacts(BaseModel):
    """The typed facts one operator entry reports at close or rollback.

    ``diff_artifact_ref`` and ``diff_sha256`` travel together; the paths live in the artifact, never
    in this bounded receipt. ``commit_sha`` and ``previous_commit`` travel together. Recovery
    mechanisms such as git history, file backups and snapshots are optional choices per environment;
    the SDK records the retained close evidence without requiring any one of them. A rollback entry
    names the entry whose commit it reverted and its own commit; ``automatic`` says whether the
    grant's ``auto_rollback`` decided it. ``reconciliation_ref`` mirrors an accepted command.
    """

    entry_ref: str
    files: SessionFileCounts = Field(default_factory=SessionFileCounts)
    diff_artifact_ref: str | None = Field(default=None, max_length=512)
    diff_sha256: str | None = Field(default=None, pattern=_SHA256_RE)
    commit_sha: str | None = None
    previous_commit: str | None = None
    claimed_paths: int = Field(default=0, ge=0)
    verification: SessionVerification
    rollback: SessionRollback | None = None
    reconciliation_ref: str | None = None

    model_config = {"extra": "forbid"}

    @field_validator("entry_ref")
    @classmethod
    def _validate_entry_ref(cls, value: str) -> str:
        if not _ENTRY_REF_RE.fullmatch(value):
            raise ValueError("entry_ref must be a stable opaque reference")
        return value

    @field_validator("commit_sha", "previous_commit")
    @classmethod
    def _validate_commit(cls, value: str | None) -> str | None:
        if value is not None and not _SHA_RE.fullmatch(value):
            raise ValueError("commit ids must be lowercase git object ids")
        return value

    @field_validator("reconciliation_ref")
    @classmethod
    def _validate_reconciliation_ref(cls, value: str | None) -> str | None:
        if value is not None and not _ENTRY_REF_RE.fullmatch(value):
            raise ValueError("reconciliation_ref must be a stable opaque reference")
        return value

    @model_validator(mode="after")
    def _validate_facts(self) -> "SessionFacts":
        violations: list[str] = []
        if (self.diff_artifact_ref is None) != (self.diff_sha256 is None):
            violations.append(SESSION_FACTS_DIFF_INCOMPLETE)
        if (self.commit_sha is None) != (self.previous_commit is None):
            violations.append(SESSION_FACTS_COMMIT_INCOMPLETE)
        if self.rollback is not None:
            if self.commit_sha is None:
                violations.append(SESSION_FACTS_ROLLBACK_INCOMPLETE)
            elif self.rollback.commit_sha != self.commit_sha:
                violations.append(
                    f"{SESSION_FACTS_ROLLBACK_COMMIT_MISMATCH}:{self.rollback.commit_sha}"
                )
        if violations:
            raise ValueError("; ".join(dict.fromkeys(violations)))
        return self


class SessionFactsError(ValueError):
    """Session facts that break the typed contract. ``violations`` are stable codes."""

    code = SESSION_FACTS_MALFORMED

    def __init__(self, violations: Sequence[str]) -> None:
        self.violations = tuple(dict.fromkeys(str(item) for item in violations))
        super().__init__(
            "session facts are malformed: "
            + ("; ".join(self.violations) or SESSION_FACTS_MALFORMED)
        )


def check_session_facts(payload: Any) -> list[str]:
    """Return stable ``SESSION_FACTS_*`` violations; an empty list means the facts conform."""

    if isinstance(payload, SessionFacts):
        return []
    try:
        SessionFacts.model_validate(payload)
    except ValidationError as exc:
        return _extract_codes(exc, _SESSION_VIOLATION_RE, SESSION_FACTS_MALFORMED)
    return []


def parse_session_facts(value: Any) -> SessionFacts:
    """Validate one session-facts object (a mapping, JSON object text or model)."""

    if isinstance(value, SessionFacts):
        return value
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="python")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise SessionFactsError([SESSION_FACTS_MALFORMED]) from exc
    if not isinstance(value, Mapping):
        raise SessionFactsError([SESSION_FACTS_MALFORMED])
    violations = check_session_facts(value)
    if violations:
        raise SessionFactsError(violations)
    return SessionFacts.model_validate(value)


def _session_from_receipt(receipt: Any) -> SessionFacts | None:
    if not isinstance(receipt, Mapping):
        return None
    nested = receipt.get("session_facts")
    if nested is not None:
        return parse_session_facts(nested)
    # A provider may make the receipt itself the typed object instead of nesting it.
    if "entry_ref" in receipt and "verification" in receipt:
        return parse_session_facts(dict(receipt))
    return None


def extract_session_facts(payload: Any) -> SessionFacts | None:
    """Read session facts from a structured result, operation facts or provider receipt.

    Accepted shapes: a :class:`SessionFacts`; a structured result with ``operation_facts``; an
    operation-facts mapping with ``session_facts`` or ``provider_receipt.session_facts``; a provider
    receipt carrying ``session_facts``; an object with those attributes. Absent facts return
    ``None``; malformed facts raise :class:`SessionFactsError`.
    """

    if payload is None:
        return None
    if isinstance(payload, SessionFacts):
        return payload
    if isinstance(payload, Mapping):
        if "operation_facts" in payload:
            return extract_session_facts(payload["operation_facts"])
        if payload.get("session_facts") is not None:
            return parse_session_facts(payload["session_facts"])
        if "provider_receipt" in payload:
            return _session_from_receipt(payload["provider_receipt"])
        if "entry_ref" in payload and "verification" in payload:
            return parse_session_facts(dict(payload))
        return None
    session = getattr(payload, "session_facts", None)
    if session is not None:
        return parse_session_facts(session)
    return _session_from_receipt(getattr(payload, "provider_receipt", None))


# -------------------------------------------------------------------------------------------------
# Entries and operator health facts.
# -------------------------------------------------------------------------------------------------


class OperatorConnectionMode(str, Enum):
    """How a UNIX identity is reached: an existing account or a managed installation."""

    EXISTING = "existing"
    MANAGED = "managed"


def _safe_host(value: str) -> str:
    text = value.strip()
    if not text or len(text) > 255 or any(
        character in _CONTROL_CHARACTERS or character.isspace() for character in text
    ):
        raise ValueError("host must be a bounded host name or address without spaces")
    return text


def _entry_workspace_root(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        return _normalize_workspace_root(value)
    except OperatorPathError as exc:
        raise ValueError(f"{OPERATOR_ENTRY_WORKSPACE_ROOT_INVALID}:{exc.path}") from exc


class OperatorEntry(BaseModel):
    """One time-limited operator entry for an independent layer template.

    The model chooses ``server_ref``, ``profile_id``, ``layer``, ``justification`` and optionally
    ``window_seconds``. The Host freezes ``host``, ``bound_fingerprint`` and ``expires_at`` before
    approval; the bound profile's optional ``workspace_root`` and ``domain_ref`` may travel too.
    ``window_seconds`` is the requested duration; when omitted the profile/layer default applies.
    Layer numbers are independent identity templates, not cumulative levels.
    """

    server_ref: str = Field(..., pattern=_SERVER_REF)
    profile_id: str = Field(..., pattern=_PROFILE_ID_RE)
    layer: OperatorLayerValue
    justification: str = Field(..., min_length=1, max_length=2_000)
    window_seconds: int | None = Field(default=None, ge=1)
    host: str = Field(..., min_length=1, max_length=255)
    bound_fingerprint: str = Field(..., pattern=_SHA256_RE)
    expires_at: datetime
    workspace_root: str | None = None
    domain_ref: str | None = None

    model_config = {"extra": "forbid"}

    @field_validator("justification")
    @classmethod
    def _validate_justification(cls, value: str) -> str:
        text = value.strip()
        if not text:
            raise ValueError("justification must not be blank")
        if any(
            character in _CONTROL_CHARACTERS and character not in "\n\r\t"
            for character in value
        ):
            raise ValueError("justification must not contain control characters")
        return text

    @field_validator("window_seconds", mode="before")
    @classmethod
    def _strict_window_seconds(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{OPERATOR_ENTRY_INVALID_WINDOW}:window_seconds")
        return value

    @field_validator("host")
    @classmethod
    def _validate_host(cls, value: str) -> str:
        return _safe_host(value)

    @field_validator("expires_at")
    @classmethod
    def _validate_expires_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expires_at must be a timezone-aware datetime")
        return value.astimezone(UTC)

    @field_validator("workspace_root")
    @classmethod
    def _validate_workspace_root(cls, value: str | None) -> str | None:
        return _entry_workspace_root(value)

    @field_validator("domain_ref")
    @classmethod
    def _validate_domain_ref(cls, value: str | None) -> str | None:
        if value is not None and not is_valid_domain(value):
            raise ValueError(f"{OPERATOR_ENTRY_INVALID_DOMAIN_REF}:{value}")
        return value

    @model_validator(mode="after")
    def _validate_entry(self) -> "OperatorEntry":
        if self.window_seconds is not None:
            ceiling = OPERATOR_LAYER_MAX_WINDOW_SECONDS[int(self.layer)]
            if self.window_seconds > ceiling:
                raise ValueError(
                    f"{OPERATOR_ENTRY_INVALID_WINDOW}:{int(self.layer)}:above_ceiling"
                )
        return self

    def effective_window_seconds(
        self, profile: OperatorProfile | Mapping[str, Any]
    ) -> int:
        """Resolve this entry's duration against ``profile``'s declared layer limits."""

        model = (
            profile
            if isinstance(profile, OperatorProfile)
            else OperatorProfile.model_validate(profile)
        )
        if model.id != self.profile_id:
            raise ValueError(f"{OPERATOR_ENTRY_PROFILE_MISMATCH}:{self.profile_id}")
        return model.window_seconds(self.layer, self.window_seconds)


class OperatorEntryError(ValueError):
    """Operator entry that breaks the typed contract. ``violations`` are stable codes."""

    code = OPERATOR_ENTRY_MALFORMED

    def __init__(self, violations: Sequence[str]) -> None:
        self.violations = tuple(dict.fromkeys(str(item) for item in violations))
        super().__init__(
            "operator entry is malformed: "
            + ("; ".join(self.violations) or OPERATOR_ENTRY_MALFORMED)
        )


def check_operator_entry(
    entry: OperatorEntry | Mapping[str, Any],
    *,
    profile: OperatorProfile | Mapping[str, Any] | None = None,
) -> list[str]:
    """Return stable ``OPERATOR_ENTRY_*`` violations for one entry and optional profile."""

    if isinstance(entry, OperatorEntry):
        model = entry
    else:
        try:
            model = OperatorEntry.model_validate(entry)
        except ValidationError as exc:
            return _extract_codes(exc, _ENTRY_VIOLATION_RE, OPERATOR_ENTRY_MALFORMED)

    if profile is None:
        return []
    if isinstance(profile, OperatorProfile):
        resolved_profile = profile
    else:
        resolved_profile = OperatorProfile.model_validate(profile)
    violations: list[str] = []
    if model.profile_id != resolved_profile.id:
        violations.append(f"{OPERATOR_ENTRY_PROFILE_MISMATCH}:{model.profile_id}")
    if not resolved_profile.supports_layer(model.layer):
        violations.append(f"{OPERATOR_ENTRY_LAYER_UNSUPPORTED}:{int(model.layer)}")
    else:
        config = resolved_profile.layer_config(model.layer)
        if model.window_seconds is not None and model.window_seconds > config.window_max_seconds:
            violations.append(f"{OPERATOR_ENTRY_INVALID_WINDOW}:{int(model.layer)}")
    return list(dict.fromkeys(violations))


def parse_operator_entry(value: Any) -> OperatorEntry:
    """Validate one operator entry from a model, mapping or JSON object text."""

    if isinstance(value, OperatorEntry):
        return value
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="python")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise OperatorEntryError([OPERATOR_ENTRY_MALFORMED]) from exc
    if not isinstance(value, Mapping):
        raise OperatorEntryError([OPERATOR_ENTRY_MALFORMED])
    violations = check_operator_entry(value)
    if violations:
        raise OperatorEntryError(violations)
    return OperatorEntry.model_validate(value)


class OperatorHealthFacts(BaseModel):
    """Health facts for one provider account bound to one UNIX identity.

    One provider account maps to one UNIX identity. ``bound_fingerprint`` binds the exact
    destination, pinned key and route, effective identity/user/layer and policy;
    ``structural_fingerprint`` identifies the profile structure independently of settings values.
    ``guarantees`` lists the capabilities the installation can actually verify.
    """

    profile_id: str = Field(..., pattern=_PROFILE_ID_RE)
    server_ref: str = Field(..., pattern=_SERVER_REF)
    host: str = Field(..., min_length=1, max_length=255)
    user: str = Field(..., pattern=_UNIX_NAME)
    layer: OperatorLayerValue
    connection_mode: OperatorConnectionMode
    workspace_root: str | None = None
    bound_fingerprint: str = Field(..., pattern=_SHA256_RE)
    structural_fingerprint: str = Field(..., pattern=_SHA256_RE)
    guarantees: list[str] = Field(default_factory=list, max_length=64)

    model_config = {"extra": "forbid"}

    @field_validator("host")
    @classmethod
    def _validate_host(cls, value: str) -> str:
        return _safe_host(value)

    @field_validator("workspace_root")
    @classmethod
    def _validate_workspace_root(cls, value: str | None) -> str | None:
        return _entry_workspace_root(value)

    @field_validator("guarantees")
    @classmethod
    def _validate_guarantees(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            if any(character in _CONTROL_CHARACTERS for character in item):
                raise ValueError("guarantees must not contain control characters")
            text = item.strip()
            if not text or len(text) > 200:
                raise ValueError(
                    "guarantees must contain non-empty strings of at most 200 characters"
                )
            if text in cleaned:
                raise ValueError("guarantees must not contain duplicates")
            cleaned.append(text)
        return cleaned


class OperatorHealthFactsError(ValueError):
    """Operator health facts that break the typed contract. ``violations`` are stable codes."""

    code = OPERATOR_HEALTH_FACTS_MALFORMED

    def __init__(self, violations: Sequence[str]) -> None:
        self.violations = tuple(dict.fromkeys(str(item) for item in violations))
        super().__init__(
            "operator health facts are malformed: "
            + ("; ".join(self.violations) or OPERATOR_HEALTH_FACTS_MALFORMED)
        )


def check_operator_health_facts(value: Any) -> list[str]:
    """Return stable ``OPERATOR_HEALTH_FACTS_*`` violations; empty means conforming."""

    if isinstance(value, OperatorHealthFacts):
        return []
    try:
        OperatorHealthFacts.model_validate(value)
    except ValidationError as exc:
        return _extract_codes(
            exc, _HEALTH_VIOLATION_RE, OPERATOR_HEALTH_FACTS_MALFORMED
        )
    return []


def parse_operator_health_facts(value: Any) -> OperatorHealthFacts:
    """Validate health facts from a model, mapping or JSON object text."""

    if isinstance(value, OperatorHealthFacts):
        return value
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="python")
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise OperatorHealthFactsError([OPERATOR_HEALTH_FACTS_MALFORMED]) from exc
    if not isinstance(value, Mapping):
        raise OperatorHealthFactsError([OPERATOR_HEALTH_FACTS_MALFORMED])
    violations = check_operator_health_facts(value)
    if violations:
        raise OperatorHealthFactsError(violations)
    return OperatorHealthFacts.model_validate(value)


#: Clear aliases for callers that name the generic record by its role.
ServerEntry = OperatorEntry
ServerHealthFacts = OperatorHealthFacts


# -------------------------------------------------------------------------------------------------
# Conformance vectors.
# -------------------------------------------------------------------------------------------------

#: Path cases: ``absolute`` is the exact resolved path, or ``violation`` the expected error code.
OPERATOR_PATH_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "relative_path_inside_the_workspace_root",
        "workspace_root": "/srv/unix-server",
        "path": "uploads/2026/report.txt",
        "absolute": "/srv/unix-server/uploads/2026/report.txt",
    },
    {
        "name": "absolute_path_inside_the_workspace_root",
        "workspace_root": "/srv/unix-server",
        "path": "/srv/unix-server/logs/app.log",
        "absolute": "/srv/unix-server/logs/app.log",
    },
    {
        "name": "parent_traversal_is_rejected",
        "workspace_root": "/srv/unix-server",
        "path": "uploads/../../etc/passwd",
        "violation": OPERATOR_PATH_TRAVERSAL,
    },
    {
        "name": "absolute_path_outside_the_workspace_root_is_rejected",
        "workspace_root": "/srv/unix-server",
        "path": "/srv/other/config",
        "violation": OPERATOR_PATH_OUTSIDE_WORKSPACE_ROOT,
    },
    {
        "name": "sibling_prefix_is_not_the_workspace_root",
        "workspace_root": "/srv/unix-server",
        "path": "/srv/unix-server-other/uploads",
        "violation": OPERATOR_PATH_OUTSIDE_WORKSPACE_ROOT,
    },
    {
        "name": "empty_path_is_rejected",
        "workspace_root": "/srv/unix-server",
        "path": "",
        "violation": OPERATOR_PATH_MALFORMED,
    },
    {
        "name": "double_slash_is_rejected",
        "workspace_root": "/srv/unix-server",
        "path": "uploads//2026",
        "violation": OPERATOR_PATH_MALFORMED,
    },
    {
        "name": "backslash_is_not_a_path_separator",
        "workspace_root": "/srv/unix-server",
        "path": "uploads\\2026",
        "violation": OPERATOR_PATH_MALFORMED,
    },
)

_OPERATOR_VECTOR_CAPABILITIES: dict[str, Any] = {
    "unix.files.read": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "unix.files.write": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "unix.shell.exec": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "unix.session.open": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "unix.session.close": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "unix.session.rollback": {
        "requirements": {"audience": ["private_internal", "team_internal"]}
    },
    "unix.server.status": {
        "requirements": {"audience": ["private_internal", "team_internal"]}
    },
}


def _layer_config_payload(
    layer: int,
    cpu_quota: str,
    memory_max: str,
    tasks_max: int,
    window_default: int,
    window_max: int,
) -> dict[str, Any]:
    return {
        "layer": layer,
        "cpu_quota": cpu_quota,
        "memory_max": memory_max,
        "tasks_max": tasks_max,
        "window_default_seconds": window_default,
        "window_max_seconds": window_max,
    }


def _operator_profile_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": "unix-server",
        "domain_ref": "external.unix",
        "transports": ["ssh", "ssm"],
        "workspace_root": "/srv/unix-server",
        "bulk_paths": ["uploads", "cache"],
        "layer2_services": ["sshd", "cron"],
        "smoke_checks": [
            {
                "id": "home-status",
                "kind": "url_status",
                "url": "https://server.example/",
                "expected_codes": [200, 301, 302],
            },
            {
                "id": "error-log",
                "kind": "log_no_new_pattern",
                "path": "logs/app.log",
                "pattern": "ERROR",
            },
            {
                "id": "sshd",
                "kind": "service_active",
                "service": "sshd",
            },
        ],
        "supported_layers": [0, 1, 2, 3],
        "layer_configs": [
            _layer_config_payload(0, "50%", "512M", 128, 1800, 7200),
            _layer_config_payload(1, "100%", "1G", 512, 3600, 7200),
            _layer_config_payload(2, "150%", "1G", 512, 1800, 3600),
            _layer_config_payload(3, "200%", "2G", 1024, 900, 1800),
        ],
        "roles": {
            "open": "unix.session.open",
            "read": "unix.files.read",
            "write": "unix.files.write",
            "exec": "unix.shell.exec",
            "close": "unix.session.close",
            "rollback": "unix.session.rollback",
            "reconcile": "unix.server.status",
            "status": "unix.server.status",
        },
    }
    payload.update(overrides)
    return payload


def _operator_entry_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "server_ref": "server:nutrivip:unix:1",
        "profile_id": "unix-server",
        "layer": 1,
        "justification": "Inspect the service logs for the approved incident.",
        "window_seconds": 1800,
        "host": "server.example",
        "bound_fingerprint": "a" * 64,
        "expires_at": "2026-12-18T12:30:00+00:00",
        "workspace_root": "/srv/unix-server",
        "domain_ref": "external.unix",
    }
    payload.update(overrides)
    return payload


def _operator_health_facts_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "profile_id": "unix-server",
        "server_ref": "server:nutrivip:unix:1",
        "host": "server.example",
        "user": "nutria-agent-rw",
        "layer": 1,
        "connection_mode": "managed",
        "workspace_root": "/srv/unix-server",
        "bound_fingerprint": "b" * 64,
        "structural_fingerprint": "c" * 64,
        "guarantees": ["audit", "ssh_certificates", "resource_limits"],
    }
    payload.update(overrides)
    return payload


#: Profile cases: ``violations`` is the exact result of :func:`check_operator_profile`.
OPERATOR_PROFILE_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "valid_unix_server_profile",
        "profile": _operator_profile_payload(),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [],
    },
    {
        "name": "valid_utility_profile_without_workspace",
        "profile": _operator_profile_payload(
            workspace_root=None,
            bulk_paths=[],
            supported_layers=[0, 1, 2, 3],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [],
    },
    {
        "name": "valid_profile_with_layer_names_and_no_layer_configs",
        "profile": _operator_profile_payload(
            supported_layers=["observe", "work"], layer_configs=[]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [],
    },
    {
        "name": "independent_layers_need_not_be_contiguous",
        "profile": _operator_profile_payload(
            supported_layers=[2], layer_configs=[]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [],
    },
    {
        "name": "duplicate_layers_are_rejected",
        "profile": _operator_profile_payload(
            supported_layers=[0, 0, 1], layer_configs=[]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DUPLICATE_LAYER:0"],
    },
    {
        "name": "a_window_above_the_layer_ceiling_is_rejected",
        "profile": _operator_profile_payload(
            supported_layers=[0, 3],
            layer_configs=[
                _layer_config_payload(3, "100%", "1G", 256, 1800, 3600),
            ],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_INVALID_LAYER_WINDOW:3:max_exceeds_ceiling"],
    },
    {
        "name": "a_window_default_above_its_maximum_is_rejected",
        "profile": _operator_profile_payload(
            layer_configs=[
                _layer_config_payload(0, "50%", "512M", 128, 7200, 3600),
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_INVALID_LAYER_WINDOW:0:default_exceeds_max"],
    },
    {
        "name": "a_layer_config_for_an_unsupported_layer_is_rejected",
        "profile": _operator_profile_payload(
            supported_layers=[0, 1],
            layer_configs=[
                _layer_config_payload(2, "100%", "1G", 256, 1800, 3600),
            ],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_LAYER_CONFIG_UNSUPPORTED:2"],
    },
    {
        "name": "duplicate_bulk_paths_are_rejected",
        "profile": _operator_profile_payload(
            bulk_paths=["uploads", "/srv/unix-server/uploads"]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DUPLICATE_BULK_PATH:uploads"],
    },
    {
        "name": "bulk_path_traversal_is_rejected",
        "profile": _operator_profile_payload(bulk_paths=["uploads/../../etc"]),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_PATH_TRAVERSAL:uploads/../../etc"],
    },
    {
        "name": "bulk_path_outside_the_root_is_rejected",
        "profile": _operator_profile_payload(bulk_paths=["/srv/other/uploads"]),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [
            "OPERATOR_PROFILE_PATH_OUTSIDE_WORKSPACE_ROOT:/srv/other/uploads"
        ],
    },
    {
        "name": "bulk_paths_require_a_workspace_root",
        "profile": _operator_profile_payload(
            workspace_root=None, bulk_paths=["uploads"]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_PATH_OUTSIDE_WORKSPACE_ROOT:uploads"],
    },
    {
        "name": "a_relative_workspace_root_is_rejected",
        "profile": _operator_profile_payload(workspace_root="srv/unix-server"),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_WORKSPACE_ROOT_INVALID:srv/unix-server"],
    },
    {
        "name": "the_root_directory_is_not_a_workspace_root",
        "profile": _operator_profile_payload(workspace_root="/"),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_WORKSPACE_ROOT_INVALID:/"],
    },
    {
        "name": "duplicate_layer2_services_are_rejected",
        "profile": _operator_profile_payload(layer2_services=["sshd", "sshd"]),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DUPLICATE_LAYER2_SERVICE:sshd"],
    },
    {
        "name": "duplicate_smoke_check_ids_are_rejected",
        "profile": _operator_profile_payload(
            smoke_checks=[
                {
                    "id": "home-status",
                    "kind": "url_status",
                    "url": "https://server.example/",
                    "expected_codes": [200],
                },
                {
                    "id": "home-status",
                    "kind": "service_active",
                    "service": "sshd",
                },
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DUPLICATE_SMOKE_CHECK_ID:home-status"],
    },
    {
        "name": "duplicate_transports_are_rejected",
        "profile": _operator_profile_payload(transports=["ssh", "ssh"]),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DUPLICATE_TRANSPORT:ssh"],
    },
    {
        "name": "unknown_role_capability_is_rejected",
        "profile": _operator_profile_payload(
            roles={
                **_operator_profile_payload()["roles"],
                "read": "unix.files.unknown",
            }
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY:read:unix.files.unknown"],
    },
    {
        "name": "public_audience_role_capability_is_rejected",
        "profile": _operator_profile_payload(),
        "capabilities": {
            **_OPERATOR_VECTOR_CAPABILITIES,
            "unix.files.read": {"requirements": {"audience": ["public_customer"]}},
        },
        "violations": ["OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE:read:unix.files.read"],
    },
    {
        "name": "declared_settings_slots_must_be_used",
        "profile": _operator_profile_payload(
            settings_slots=["site_urls"],
            smoke_checks=[
                {
                    "id": "sshd",
                    "kind": "service_active",
                    "service": "sshd",
                }
            ],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED:site_urls"],
    },
    {
        "name": "an_external_log_may_live_outside_the_workspace_root",
        "profile": _operator_profile_payload(
            smoke_checks=[
                {
                    "id": "auth-log",
                    "kind": "log_no_new_pattern",
                    "path": "/var/log/auth.log",
                    "pattern": "Failed password",
                }
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [],
    },
)


#: Entry cases: ``violations`` is the exact result of :func:`check_operator_entry`.
OPERATOR_ENTRY_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "valid_entry_with_explicit_window",
        "entry": _operator_entry_payload(),
        "violations": [],
    },
    {
        "name": "valid_entry_without_optional_fields",
        "entry": _operator_entry_payload(
            window_seconds=None, workspace_root=None, domain_ref=None
        ),
        "violations": [],
    },
    {
        "name": "independent_layer_name_is_accepted",
        "entry": _operator_entry_payload(layer="services"),
        "violations": [],
    },
    {
        "name": "window_above_the_layer_ceiling_is_rejected",
        "entry": _operator_entry_payload(layer=3, window_seconds=3600),
        "violations": ["OPERATOR_ENTRY_INVALID_WINDOW:3:above_ceiling"],
    },
    {
        "name": "non_positive_window_is_rejected",
        "entry": _operator_entry_payload(window_seconds=0),
        "violations": ["OPERATOR_ENTRY_MALFORMED:window_seconds"],
    },
    {
        "name": "relative_entry_workspace_root_is_rejected",
        "entry": _operator_entry_payload(workspace_root="srv/site"),
        "violations": ["OPERATOR_ENTRY_WORKSPACE_ROOT_INVALID:srv/site"],
    },
    {
        "name": "invalid_entry_domain_ref_is_rejected",
        "entry": _operator_entry_payload(domain_ref="not.a.domain"),
        "violations": ["OPERATOR_ENTRY_INVALID_DOMAIN_REF:not.a.domain"],
    },
)


#: Health-fact cases: ``violations`` is the exact result of :func:`check_operator_health_facts`.
OPERATOR_HEALTH_FACTS_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "valid_managed_health_facts",
        "facts": _operator_health_facts_payload(),
        "violations": [],
    },
    {
        "name": "valid_existing_connection_without_workspace",
        "facts": _operator_health_facts_payload(
            connection_mode="existing", workspace_root=None, guarantees=[]
        ),
        "violations": [],
    },
    {
        "name": "unknown_connection_mode_is_rejected",
        "facts": _operator_health_facts_payload(connection_mode="unknown"),
        "violations": ["OPERATOR_HEALTH_FACTS_MALFORMED:connection_mode"],
    },
    {
        "name": "invalid_guarantee_string_is_rejected",
        "facts": _operator_health_facts_payload(guarantees=[""]),
        "violations": ["OPERATOR_HEALTH_FACTS_MALFORMED:guarantees"],
    },
)


_SESSION_FACT_CHECKS = [
    {"check_id": "home-status", "state": "verified"},
    {"check_id": "error-log", "state": "verified"},
    {"check_id": "sshd", "state": "verified"},
]


def _session_facts_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "entry_ref": "entry:nutrivip:server:1",
        "files": {"created": 1, "modified": 2, "deleted": 0},
        "diff_artifact_ref": "artifact:diff-1",
        "diff_sha256": "a" * 64,
        "commit_sha": "b" * 40,
        "previous_commit": "c" * 40,
        "claimed_paths": 3,
        "verification": {"state": "verified", "checks": list(_SESSION_FACT_CHECKS)},
        "reconciliation_ref": None,
    }
    payload.update(overrides)
    return payload


#: Session cases: ``violations`` is the exact result of :func:`check_session_facts`.
SESSION_FACTS_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "closed_verified_entry",
        "facts": _session_facts_payload(),
        "violations": [],
    },
    {
        "name": "accepted_command_with_reconciliation",
        "facts": _session_facts_payload(
            reconciliation_ref="reconcile:server-command:42",
            commit_sha="b" * 40,
            previous_commit="c" * 40,
        ),
        "violations": [],
    },
    {
        "name": "diff_reference_requires_sha256",
        "facts": _session_facts_payload(diff_sha256=None),
        "violations": [SESSION_FACTS_DIFF_INCOMPLETE],
    },
    {
        "name": "commit_requires_previous_commit",
        "facts": _session_facts_payload(previous_commit=None),
        "violations": [SESSION_FACTS_COMMIT_INCOMPLETE],
    },
    {
        "name": "verified_requires_checks",
        "facts": _session_facts_payload(
            verification={"state": "verified", "checks": []}
        ),
        "violations": [f"{SESSION_FACTS_VERIFICATION_INCOHERENT}:verified:unavailable"],
    },
    {
        "name": "mismatch_requires_a_mismatched_check",
        "facts": _session_facts_payload(
            verification={"state": "mismatch", "checks": list(_SESSION_FACT_CHECKS)}
        ),
        "violations": [f"{SESSION_FACTS_VERIFICATION_INCOHERENT}:mismatch:verified"],
    },
    {
        "name": "any_mismatch_makes_the_whole_verification_mismatch",
        "facts": _session_facts_payload(
            verification={
                "state": "unavailable",
                "checks": [
                    {"check_id": "home-status", "state": "verified"},
                    {"check_id": "error-log", "state": "mismatch"},
                ],
            }
        ),
        "violations": [f"{SESSION_FACTS_VERIFICATION_INCOHERENT}:unavailable:mismatch"],
    },
    {
        "name": "duplicate_check_results_are_rejected",
        "facts": _session_facts_payload(
            verification={
                "state": "verified",
                "checks": [
                    {"check_id": "home-status", "state": "verified"},
                    {"check_id": "home-status", "state": "verified"},
                ],
            }
        ),
        "violations": [f"{SESSION_FACTS_DUPLICATE_CHECK}:home-status"],
    },
    {
        "name": "rollback_requires_the_rollback_commit",
        "facts": _session_facts_payload(
            commit_sha=None,
            previous_commit=None,
            rollback={
                "commit_sha": "d" * 40,
                "of_entry_ref": "entry:nutrivip:server:1",
                "automatic": False,
            },
        ),
        "violations": [SESSION_FACTS_ROLLBACK_INCOMPLETE],
    },
    {
        "name": "rollback_commit_must_be_the_entry_commit",
        "facts": _session_facts_payload(
            rollback={
                "commit_sha": "d" * 40,
                "of_entry_ref": "entry:nutrivip:server:1",
                "automatic": False,
            }
        ),
        "violations": [f"{SESSION_FACTS_ROLLBACK_COMMIT_MISMATCH}:{'d' * 40}"],
    },
    {
        "name": "malformed_entry_ref_is_reported_by_field",
        "facts": _session_facts_payload(entry_ref="entry ref"),
        "violations": ["SESSION_FACTS_MALFORMED:entry_ref"],
    },
    {
        "name": "negative_file_counts_are_rejected",
        "facts": _session_facts_payload(files={"created": -1}),
        "violations": ["SESSION_FACTS_MALFORMED:files.created"],
    },
)
