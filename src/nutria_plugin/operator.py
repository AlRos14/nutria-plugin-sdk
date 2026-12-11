"""Level-2 operator server profiles (ADR-0022) and the session facts a close reports.

A *server profile* is the manifest's declaration of one server an agent may enter: the application
kind, user/group and root, the git-excluded bulk paths, the database, the layer-2 services, smoke
checks, per-layer resource limits and entry windows, and the layers the profile supports. A *layer*
is one UNIX identity per agent (``0 observe``, ``1 work``, ``2 services``,
``3 administration``); the kernel, not a path or command allowlist, decides what that identity may
do. The Host stores the profile fingerprint in the grant; the plugin opens the session as the layer
user with an OpenSSH certificate that lives only inside the approved window.

A *session fact* is the typed close receipt: what the entry created, modified and deleted, the diff
artifact and its hash, the commit and its parent, the database dump receipt, the verification of the
profile's checks and the rollback handle. Plugins report it as
``operation_facts.session_facts`` or inside ``operation_facts.provider_receipt.session_facts``;
``OperationFacts`` lifts the nested form into its typed field.

The mechanism here is generic: it validates data. It contains no domain logic, no provider name and
no command interpretation.
``OPERATOR_PROFILE_CONFORMANCE_VECTORS``, ``OPERATOR_PATH_CONFORMANCE_VECTORS`` and
``SESSION_FACTS_CONFORMANCE_VECTORS`` are the shared cases for plugin tests and Host adapters.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Mapping, Sequence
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
OPERATOR_PROFILE_APPLICATION_ROOT_INVALID = "OPERATOR_PROFILE_APPLICATION_ROOT_INVALID"
OPERATOR_PROFILE_PATH_MALFORMED = "OPERATOR_PROFILE_PATH_MALFORMED"
OPERATOR_PROFILE_PATH_TRAVERSAL = "OPERATOR_PROFILE_PATH_TRAVERSAL"
OPERATOR_PROFILE_PATH_OUTSIDE_APPLICATION_ROOT = (
    "OPERATOR_PROFILE_PATH_OUTSIDE_APPLICATION_ROOT"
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
OPERATOR_PROFILE_INVALID_DATABASE = "OPERATOR_PROFILE_INVALID_DATABASE"
OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY = "OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY"
OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE = "OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE"
OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED = "OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED"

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
OPERATOR_PATH_OUTSIDE_APPLICATION_ROOT = "OPERATOR_PATH_OUTSIDE_APPLICATION_ROOT"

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
SESSION_FACTS_DB_BACKUP_INCOMPLETE = "SESSION_FACTS_DB_BACKUP_INCOMPLETE"

_VIOLATION_RE = re.compile(r"OPERATOR_(?:PROFILE|PATH)_[A-Z0-9_]+(?::[^;]+)?")
_SESSION_VIOLATION_RE = re.compile(r"SESSION_FACTS_[A-Z0-9_]+(?::[^;]+)?")
_SHA_RE = re.compile(r"^[0-9a-f]{7,64}$")
_ENTRY_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_UNIX_NAME = r"^[a-z_][a-z0-9_.-]{0,31}$"
_SMOKE_ID = r"^[a-z][a-z0-9-]{0,63}$"
_CAPABILITY_ID = r"^[a-z][a-z0-9_.-]{0,127}$"
_SERVICE_NAME = r"^[A-Za-z0-9][A-Za-z0-9@_.:-]{0,127}$"
_DATABASE_NAME = r"^[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}$"
_CPU_QUOTA = r"^(?:[0-9]{1,4}%|infinity)$"
_MEMORY_MAX = r"^(?:[0-9]+[KMGT](?:iB)?|infinity)$"
_CONTROL_CHARACTERS = frozenset(chr(code) for code in range(32)) | {"\x7f"}
_PROFILE_PATH_CODES = {
    OPERATOR_PATH_MALFORMED: OPERATOR_PROFILE_PATH_MALFORMED,
    OPERATOR_PATH_TRAVERSAL: OPERATOR_PROFILE_PATH_TRAVERSAL,
    OPERATOR_PATH_OUTSIDE_APPLICATION_ROOT: OPERATOR_PROFILE_PATH_OUTSIDE_APPLICATION_ROOT,
}

#: The hard ceiling for one entry window, per layer (ADR-0022 §2/§6).
OPERATOR_LAYER_MAX_WINDOW_SECONDS: dict[int, int] = {
    0: 2 * 60 * 60,
    1: 2 * 60 * 60,
    2: 60 * 60,
    3: 30 * 60,
}


class OperatorPathError(ValueError):
    """A path that is empty, malformed, traversing or outside the application root."""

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


def _normalize_application_root(value: str) -> str:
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


def _profile_application_root(value: str) -> str:
    try:
        return _normalize_application_root(value)
    except OperatorPathError as exc:
        raise ValueError(f"{OPERATOR_PROFILE_APPLICATION_ROOT_INVALID}:{exc.path}") from exc


def operator_absolute_path(application_root: str, path: str) -> PurePosixPath:
    """Resolve ``path`` (relative or absolute) and require it inside ``application_root``.

    Relative paths resolve against the application root. Absolute paths must be the root itself or
    a descendant. The function raises :class:`OperatorPathError` with a stable code; it never
    normalises ``..`` away, so a traversal attempt is reported instead of silently contained.
    """

    root = PurePosixPath(_normalize_application_root(application_root))
    absolute, parts = _path_parts(path)
    candidate = PurePosixPath(_join_path(True, parts)) if absolute else root.joinpath(*parts)
    if candidate == root or root in candidate.parents:
        return candidate
    raise OperatorPathError(OPERATOR_PATH_OUTSIDE_APPLICATION_ROOT, path)


def operator_path_within(application_root: str, path: str) -> bool:
    """Whether ``path`` resolves inside ``application_root``; malformed input is simply not within."""

    try:
        operator_absolute_path(application_root, path)
    except OperatorPathError:
        return False
    return True


def _profile_bulk_path(application_root: str, value: str) -> str:
    """One git-excluded bulk path, normalised to a path relative to the application root."""

    try:
        absolute = operator_absolute_path(application_root, value)
    except OperatorPathError as exc:
        code = _PROFILE_PATH_CODES.get(exc.code, OPERATOR_PROFILE_PATH_MALFORMED)
        raise ValueError(f"{code}:{exc.path}") from exc
    root = PurePosixPath(_normalize_application_root(application_root))
    if absolute == root:
        raise ValueError(f"{OPERATOR_PROFILE_PATH_MALFORMED}:{value}")
    return absolute.relative_to(root).as_posix()


class OperatorLayer(IntEnum):
    """One UNIX identity per agent. Layers are cumulative in power, separate in identity."""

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
    except ValueError:
        return value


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


class OperatorApplicationKind(str, Enum):
    """The closed application vocabulary one server profile describes."""

    WORDPRESS = "wordpress"
    ODOO = "odoo"
    GENERIC = "generic"


class OperatorDatabaseKind(str, Enum):
    """The closed database vocabulary for the dump helper and the layer-0 account."""

    MARIADB = "mariadb"
    MYSQL = "mysql"
    POSTGRESQL = "postgresql"
    NONE = "none"


class OperatorDatabase(BaseModel):
    """The application database: its engine kind and name (``name`` is absent only for ``none``)."""

    kind: OperatorDatabaseKind
    name: str | None = Field(default=None, pattern=_DATABASE_NAME)

    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def _validate_database(self) -> "OperatorDatabase":
        if self.kind == OperatorDatabaseKind.NONE and self.name:
            raise ValueError(f"{OPERATOR_PROFILE_INVALID_DATABASE}:none_with_name")
        if self.kind != OperatorDatabaseKind.NONE and not self.name:
            raise ValueError(
                f"{OPERATOR_PROFILE_INVALID_DATABASE}:{_enum_value(self.kind)}_without_name"
            )
        return self


class OperatorLayerConfig(BaseModel):
    """Resource limits and the entry window for one layer.

    ``cpu_quota`` is a systemd ``CPUQuota`` value (``50%``, ``200%`` or ``infinity``),
    ``memory_max`` a systemd ``MemoryMax`` value (``512M``, ``1G`` or ``infinity``) and
    ``tasks_max`` the systemd ``TasksMax`` count. The window defaults/maxima are seconds; a
    profile may never declare a maximum above the layer ceiling (layers 0/1 at most 2 h, layer 2
    at most 1 h, layer 3 at most 30 min).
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

    model_config = {"extra": "forbid"}


class OperatorSettingsSlot(str, Enum):
    """The closed store-value slots a manifest profile may declare.

    A slot is a promise that the installed profile is a template for one owner-edited value.
    ``bind_operator_profile`` fills it from the plugin settings; the unbound value only has to be a
    valid shape so the manifest can be validated before it is installed.
    """

    APPLICATION_ROOT = "application_root"
    APPLICATION_USER = "application_user"
    APPLICATION_GROUP = "application_group"
    SITE_URLS = "site_urls"
    SERVICE = "service"
    LOG_PATH = "log_path"
    DATABASE_NAME = "database_name"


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

    ``path`` may be relative to the application root or an absolute path anywhere the layer user
    (or its group) can read; the layer, not the profile, decides whether the read succeeds.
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
    """One declared server in a plugin manifest (ADR-0022 §6).

    The profile is the ceiling the store grant is approved against. It declares the application,
    its root and git-excluded bulk paths, the database, the layer-2 services, smoke checks,
    per-layer resource limits and windows, and the supported layers. It declares **no** paths an
    entry may touch and **no** commands it may run: the layer's UNIX identity is the permission.
    The Host stores :meth:`fingerprint`; a profile change makes the grant stale until re-approved.
    """

    id: str = Field(..., pattern=r"^[a-z][a-z0-9-]{0,63}$")
    #: Business domain of the changes (a known root or a provider subdomain).
    domain_ref: str
    transports: list[OperatorTransport] = Field(..., min_length=1)
    application_kind: OperatorApplicationKind
    #: UNIX user the application runs as (``www-data`` for WordPress, ``odoo`` for Odoo).
    application_user: str = Field(..., pattern=_UNIX_NAME)
    #: UNIX group the application owns its tree with.
    application_group: str = Field(..., pattern=_UNIX_NAME)
    #: Absolute POSIX path of the application root; the git worktree and the layer ACLs anchor here.
    application_root: str
    #: Store values the installed profile declares as owner-edited settings. The declared values
    #: above/below remain shape templates; ``bind_operator_profile`` fills them from settings.
    settings_slots: list[OperatorSettingsSlot] = Field(default_factory=list)
    #: Paths inside the application tree excluded from git (uploads, caches): relative to
    #: ``application_root`` once validated.
    bulk_paths: list[str] = Field(default_factory=list, max_length=64)
    database: OperatorDatabase
    #: Services whose configuration layer 2 owns and may validate/reload (layer 2 only).
    layer2_services: list[str] = Field(default_factory=list, max_length=32)
    smoke_checks: list[OperatorSmokeCheck] = Field(default_factory=list)
    #: The layers this profile supports, e.g. ``[0, 1]`` while layers 2/3 are not yet onboarded.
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

    @field_validator("application_root")
    @classmethod
    def _validate_application_root(cls, value: str) -> str:
        return _profile_application_root(value)

    @field_validator("bulk_paths")
    @classmethod
    def _validate_bulk_paths(cls, value: list[str]) -> list[str]:
        # Shape only here; containment against application_root is a cross-field check below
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
            try:
                normalized_bulk.append(_profile_bulk_path(self.application_root, item))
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
        if (
            "database_name" in declared_slots
            and _enum_value(self.database.kind) == OperatorDatabaseKind.NONE.value
        ):
            violations.append(f"{OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED}:database_name")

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
            return _extract_codes(exc, _VIOLATION_RE, OPERATOR_PROFILE_MALFORMED)

    capability_map = _capability_map(capabilities)
    if capability_map is None:
        return []

    violations: list[str] = []
    for role, capability_id in model.roles.model_dump().items():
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
                    exc, _VIOLATION_RE, OPERATOR_PROFILE_MALFORMED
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


def _settings_application_root(settings: Mapping[str, Any]) -> str:
    slot = OperatorSettingsSlot.APPLICATION_ROOT.value
    try:
        return _normalize_application_root(_settings_text(settings, slot))
    except OperatorPathError as exc:
        raise _binding_error(slot) from exc


def _settings_unix_name(settings: Mapping[str, Any], slot: str) -> str:
    text = _settings_text(settings, slot)
    if not re.fullmatch(_UNIX_NAME, text):
        raise _binding_error(slot)
    return text


def _settings_database_name(settings: Mapping[str, Any]) -> str:
    slot = OperatorSettingsSlot.DATABASE_NAME.value
    text = _settings_text(settings, slot)
    if not re.fullmatch(_DATABASE_NAME, text):
        raise _binding_error(slot)
    return text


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

    ``application_root`` (absolute path), ``application_user``/``application_group`` (UNIX names),
    ``database_name``, ``site_urls`` (1-20 absolute http(s) URLs), ``service`` (systemd unit) and
    ``log_path`` (a log path relative to the root or absolute, or ``None`` to disable the
    log smoke check).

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
                _extract_codes(exc, _VIOLATION_RE, OPERATOR_PROFILE_MALFORMED)
            ) from exc

    slots = {_enum_value(item) for item in model.settings_slots}
    if not slots:
        return OperatorProfile.model_validate(model.model_dump(mode="json"))

    if not isinstance(settings, Mapping):
        raise OperatorProfileBindingError([OPERATOR_PROFILE_BINDING_INVALID])

    data = model.model_dump(mode="json")
    if OperatorSettingsSlot.APPLICATION_ROOT.value in slots:
        data["application_root"] = _settings_application_root(settings)
    if OperatorSettingsSlot.APPLICATION_USER.value in slots:
        data["application_user"] = _settings_unix_name(
            settings, OperatorSettingsSlot.APPLICATION_USER.value
        )
    if OperatorSettingsSlot.APPLICATION_GROUP.value in slots:
        data["application_group"] = _settings_unix_name(
            settings, OperatorSettingsSlot.APPLICATION_GROUP.value
        )
    if OperatorSettingsSlot.DATABASE_NAME.value in slots:
        if _enum_value(model.database.kind) == OperatorDatabaseKind.NONE.value:
            raise _binding_error(OperatorSettingsSlot.DATABASE_NAME.value)
        data["database"] = {
            **dict(data.get("database") or {}),
            "name": _settings_database_name(settings),
        }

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
            _extract_codes(exc, _VIOLATION_RE, OPERATOR_PROFILE_BINDING_INVALID)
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
    if OperatorSettingsSlot.APPLICATION_ROOT.value in slots:
        data["application_root"] = f"/{_SETTINGS_MARKER}/application_root"
    if OperatorSettingsSlot.APPLICATION_USER.value in slots:
        data["application_user"] = f"{_SETTINGS_MARKER}_application_user"
    if OperatorSettingsSlot.APPLICATION_GROUP.value in slots:
        data["application_group"] = f"{_SETTINGS_MARKER}_application_group"
    if OperatorSettingsSlot.DATABASE_NAME.value in slots:
        database = dict(data.get("database") or {})
        database["name"] = "nutria_settings_database"
        data["database"] = database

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
    in this bounded receipt. ``commit_sha`` and ``previous_commit`` travel together.
    ``db_backup_ref`` and ``db_backup_sha256`` travel together and name the consistent database
    dump taken at open for a layer 1+ entry (ADR-0022 §5); the dump itself stays root-only on the
    server. A rollback entry names the entry whose commit it reverted and its own commit;
    ``automatic`` says whether the grant's ``auto_rollback`` decided it. ``reconciliation_ref``
    mirrors an accepted command.
    """

    entry_ref: str
    files: SessionFileCounts = Field(default_factory=SessionFileCounts)
    diff_artifact_ref: str | None = Field(default=None, max_length=512)
    diff_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    commit_sha: str | None = None
    previous_commit: str | None = None
    db_backup_ref: str | None = Field(default=None, max_length=512)
    db_backup_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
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
        if (self.db_backup_ref is None) != (self.db_backup_sha256 is None):
            violations.append(SESSION_FACTS_DB_BACKUP_INCOMPLETE)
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
# Conformance vectors.
# -------------------------------------------------------------------------------------------------

#: Path cases: ``absolute`` is the exact resolved path, or ``violation`` the expected error code.
OPERATOR_PATH_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "relative_path_inside_the_application_root",
        "application_root": "/var/www/wordpress",
        "path": "wp-content/themes/nutrivip-child",
        "absolute": "/var/www/wordpress/wp-content/themes/nutrivip-child",
    },
    {
        "name": "absolute_path_inside_the_application_root",
        "application_root": "/var/www/wordpress",
        "path": "/var/www/wordpress/wp-content/debug.log",
        "absolute": "/var/www/wordpress/wp-content/debug.log",
    },
    {
        "name": "parent_traversal_is_rejected",
        "application_root": "/var/www/wordpress",
        "path": "wp-content/themes/../../wp-config.php",
        "violation": OPERATOR_PATH_TRAVERSAL,
    },
    {
        "name": "absolute_path_outside_the_application_root_is_rejected",
        "application_root": "/var/www/wordpress",
        "path": "/var/www/another-store/wp-content",
        "violation": OPERATOR_PATH_OUTSIDE_APPLICATION_ROOT,
    },
    {
        "name": "sibling_prefix_is_not_the_application_root",
        "application_root": "/var/www/wordpress",
        "path": "/var/www/wordpress-other/wp-content",
        "violation": OPERATOR_PATH_OUTSIDE_APPLICATION_ROOT,
    },
    {
        "name": "empty_path_is_rejected",
        "application_root": "/var/www/wordpress",
        "path": "",
        "violation": OPERATOR_PATH_MALFORMED,
    },
    {
        "name": "double_slash_is_rejected",
        "application_root": "/var/www/wordpress",
        "path": "wp-content//themes",
        "violation": OPERATOR_PATH_MALFORMED,
    },
    {
        "name": "backslash_is_not_a_path_separator",
        "application_root": "/var/www/wordpress",
        "path": "wp-content\\themes",
        "violation": OPERATOR_PATH_MALFORMED,
    },
)

_OPERATOR_VECTOR_CAPABILITIES: dict[str, Any] = {
    "wp.theme.read": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "wp.theme.write": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "wp.operator.exec": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "wp.session.open": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "wp.session.close": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "wp.session.rollback": {
        "requirements": {"audience": ["private_internal", "team_internal"]}
    },
    "wp.operator.status": {
        "requirements": {"audience": ["private_internal", "team_internal"]}
    },
}


def _operator_profile_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": "wordpress-server",
        "domain_ref": "content.wordpress",
        "transports": ["ssh", "ssm"],
        "application_kind": "wordpress",
        "application_user": "www-data",
        "application_group": "www-data",
        "application_root": "/var/www/wordpress",
        "bulk_paths": ["wp-content/uploads", "wp-content/cache"],
        "database": {"kind": "mariadb", "name": "wordpress"},
        "layer2_services": ["nginx", "php8.2-fpm"],
        "smoke_checks": [
            {
                "id": "home-status",
                "kind": "url_status",
                "url": "https://nutrivip.example/",
                "expected_codes": [200, 301, 302],
            },
            {
                "id": "php-fatal",
                "kind": "log_no_new_pattern",
                "path": "wp-content/debug.log",
                "pattern": "PHP Fatal error",
            },
            {
                "id": "php-fpm",
                "kind": "service_active",
                "service": "php8.2-fpm",
            },
        ],
        "supported_layers": [0, 1],
        "layer_configs": [
            {
                "layer": 0,
                "cpu_quota": "50%",
                "memory_max": "512M",
                "tasks_max": 128,
                "window_default_seconds": 1800,
                "window_max_seconds": 7200,
            },
            {
                "layer": 1,
                "cpu_quota": "100%",
                "memory_max": "1G",
                "tasks_max": 512,
                "window_default_seconds": 3600,
                "window_max_seconds": 7200,
            },
        ],
        "roles": {
            "open": "wp.session.open",
            "read": "wp.theme.read",
            "write": "wp.theme.write",
            "exec": "wp.operator.exec",
            "close": "wp.session.close",
            "rollback": "wp.session.rollback",
            "reconcile": "wp.operator.status",
            "status": "wp.operator.status",
        },
    }
    payload.update(overrides)
    return payload


#: Profile cases: ``violations`` is the exact result of :func:`check_operator_profile`.
OPERATOR_PROFILE_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "valid_wordpress_server_profile",
        "profile": _operator_profile_payload(),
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
        "name": "duplicate_layers_are_rejected",
        "profile": _operator_profile_payload(supported_layers=[0, 0, 1]),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DUPLICATE_LAYER:0"],
    },
    {
        "name": "a_window_above_the_layer_ceiling_is_rejected",
        "profile": _operator_profile_payload(
            supported_layers=[0, 3],
            layer_configs=[
                {
                    "layer": 3,
                    "cpu_quota": "100%",
                    "memory_max": "1G",
                    "tasks_max": 256,
                    "window_default_seconds": 1800,
                    "window_max_seconds": 3600,
                }
            ],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_INVALID_LAYER_WINDOW:3:max_exceeds_ceiling"],
    },
    {
        "name": "a_window_default_above_its_maximum_is_rejected",
        "profile": _operator_profile_payload(
            layer_configs=[
                {
                    "layer": 0,
                    "cpu_quota": "50%",
                    "memory_max": "512M",
                    "tasks_max": 128,
                    "window_default_seconds": 7200,
                    "window_max_seconds": 3600,
                }
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_INVALID_LAYER_WINDOW:0:default_exceeds_max"],
    },
    {
        "name": "a_layer_config_for_an_unsupported_layer_is_rejected",
        "profile": _operator_profile_payload(
            layer_configs=[
                {
                    "layer": 2,
                    "cpu_quota": "100%",
                    "memory_max": "1G",
                    "tasks_max": 256,
                    "window_default_seconds": 1800,
                    "window_max_seconds": 3600,
                }
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_LAYER_CONFIG_UNSUPPORTED:2"],
    },
    {
        "name": "duplicate_bulk_paths_are_rejected",
        "profile": _operator_profile_payload(
            bulk_paths=["wp-content/uploads", "/var/www/wordpress/wp-content/uploads"]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DUPLICATE_BULK_PATH:wp-content/uploads"],
    },
    {
        "name": "bulk_path_traversal_is_rejected",
        "profile": _operator_profile_payload(bulk_paths=["wp-content/../../etc"]),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_PATH_TRAVERSAL:wp-content/../../etc"],
    },
    {
        "name": "bulk_path_outside_the_root_is_rejected",
        "profile": _operator_profile_payload(bulk_paths=["/var/www/other/uploads"]),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [
            "OPERATOR_PROFILE_PATH_OUTSIDE_APPLICATION_ROOT:/var/www/other/uploads"
        ],
    },
    {
        "name": "a_relative_application_root_is_rejected",
        "profile": _operator_profile_payload(application_root="var/www/wordpress"),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_APPLICATION_ROOT_INVALID:var/www/wordpress"],
    },
    {
        "name": "a_database_without_a_name_is_rejected",
        "profile": _operator_profile_payload(database={"kind": "mariadb"}),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_INVALID_DATABASE:mariadb_without_name"],
    },
    {
        "name": "a_named_database_of_kind_none_is_rejected",
        "profile": _operator_profile_payload(
            database={"kind": "none", "name": "wordpress"}
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_INVALID_DATABASE:none_with_name"],
    },
    {
        "name": "duplicate_layer2_services_are_rejected",
        "profile": _operator_profile_payload(layer2_services=["nginx", "nginx"]),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DUPLICATE_LAYER2_SERVICE:nginx"],
    },
    {
        "name": "duplicate_smoke_check_ids_are_rejected",
        "profile": _operator_profile_payload(
            smoke_checks=[
                {
                    "id": "home-status",
                    "kind": "url_status",
                    "url": "https://nutrivip.example/",
                    "expected_codes": [200],
                },
                {
                    "id": "home-status",
                    "kind": "service_active",
                    "service": "php8.2-fpm",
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
                "read": "wp.theme.unknown",
            }
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY:read:wp.theme.unknown"],
    },
    {
        "name": "public_audience_role_capability_is_rejected",
        "profile": _operator_profile_payload(),
        "capabilities": {
            **_OPERATOR_VECTOR_CAPABILITIES,
            "wp.theme.read": {"requirements": {"audience": ["public_customer"]}},
        },
        "violations": ["OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE:read:wp.theme.read"],
    },
    {
        "name": "declared_settings_slots_must_be_used",
        "profile": _operator_profile_payload(
            settings_slots=["site_urls"],
            smoke_checks=[
                {
                    "id": "php-fpm",
                    "kind": "service_active",
                    "service": "php8.2-fpm",
                }
            ],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED:site_urls"],
    },
    {
        "name": "an_external_log_may_live_outside_the_application_root",
        "profile": _operator_profile_payload(
            smoke_checks=[
                {
                    "id": "php-fatal",
                    "kind": "log_no_new_pattern",
                    "path": "/var/log/php8.2-fpm.log",
                    "pattern": "PHP Fatal error",
                }
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [],
    },
)


_SESSION_FACT_CHECKS = [
    {"check_id": "home-status", "state": "verified"},
    {"check_id": "php-fatal", "state": "verified"},
    {"check_id": "php-fpm", "state": "verified"},
]


def _session_facts_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "entry_ref": "entry:nutrivip:wp-child-theme:1",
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
                    {"check_id": "php-fatal", "state": "mismatch"},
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
                "of_entry_ref": "entry:nutrivip:wp-child-theme:1",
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
                "of_entry_ref": "entry:nutrivip:wp-child-theme:1",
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
