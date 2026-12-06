"""Level-2 operator profiles and the session facts a close reports.

An *operator profile* is the manifest's declaration of one server domain: the paths an entry may
touch, the closed operations each path allows, the exact commands the server's sudoers grants, the
smoke checks used by automatic rollback, the git baseline and the role map from the Host's operator
roles to capabilities. The Host stores the profile fingerprint in the grant; the plugin validates
paths against this declaration and the server's Unix users and permissions remain the authority.

A *session fact* is the typed close receipt: what the entry created, modified and deleted, the diff
artifact and its hash, the commit and its parent, the verification of the profile's checks and the
rollback handle. Plugins report it as ``operation_facts.session_facts`` or inside
``operation_facts.provider_receipt.session_facts``; ``OperationFacts`` lifts the nested form into
its typed field.

The mechanism here is generic: it validates data and renders exact argv. It contains no domain
logic, no provider name and no command interpretation. ``OPERATOR_PROFILE_CONFORMANCE_VECTORS``,
``OPERATOR_PATH_CONFORMANCE_VECTORS`` and ``SESSION_FACTS_CONFORMANCE_VECTORS`` are the shared
cases for plugin tests and Host adapters.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Mapping, Sequence
from enum import Enum
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal, Union
from urllib.parse import urlparse

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from .capabilities import CompletionBasis
from .domains import is_valid_domain


def _enum_value(value: Any) -> str:
    """Return the wire value of an enum member (``str(StrEnum)`` is not portable)."""

    return str(getattr(value, "value", value))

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
]

# -------------------------------------------------------------------------------------------------
# Profile validation codes. Each may carry a ``:<detail>`` suffix; details never echo a secret.
# -------------------------------------------------------------------------------------------------

OPERATOR_PROFILE_MALFORMED = "OPERATOR_PROFILE_MALFORMED"
OPERATOR_PROFILE_INVALID_DOMAIN_REF = "OPERATOR_PROFILE_INVALID_DOMAIN_REF"
OPERATOR_PROFILE_DOMAIN_ROOT_INVALID = "OPERATOR_PROFILE_DOMAIN_ROOT_INVALID"
OPERATOR_PROFILE_PATH_MALFORMED = "OPERATOR_PROFILE_PATH_MALFORMED"
OPERATOR_PROFILE_PATH_TRAVERSAL = "OPERATOR_PROFILE_PATH_TRAVERSAL"
OPERATOR_PROFILE_PATH_OUTSIDE_DOMAIN = "OPERATOR_PROFILE_PATH_OUTSIDE_DOMAIN"
OPERATOR_PROFILE_DUPLICATE_PATH = "OPERATOR_PROFILE_DUPLICATE_PATH"
OPERATOR_PROFILE_DUPLICATE_OPERATION = "OPERATOR_PROFILE_DUPLICATE_OPERATION"
OPERATOR_PROFILE_DUPLICATE_TRANSPORT = "OPERATOR_PROFILE_DUPLICATE_TRANSPORT"
OPERATOR_PROFILE_DUPLICATE_DISPOSABLE_PATH = "OPERATOR_PROFILE_DUPLICATE_DISPOSABLE_PATH"
OPERATOR_PROFILE_DISPOSABLE_NOT_IN_DOMAIN = "OPERATOR_PROFILE_DISPOSABLE_NOT_IN_DOMAIN"
OPERATOR_PROFILE_DISPOSABLE_OVERLAPS_CLAIMS = "OPERATOR_PROFILE_DISPOSABLE_OVERLAPS_CLAIMS"
OPERATOR_PROFILE_CLAIMS_DIR_OUTSIDE_DOMAIN = "OPERATOR_PROFILE_CLAIMS_DIR_OUTSIDE_DOMAIN"
OPERATOR_PROFILE_CLAIMS_DIR_NOT_EXCLUDED = "OPERATOR_PROFILE_CLAIMS_DIR_NOT_EXCLUDED"
OPERATOR_PROFILE_GIT_EXCLUDE_OUTSIDE_DOMAIN = "OPERATOR_PROFILE_GIT_EXCLUDE_OUTSIDE_DOMAIN"
OPERATOR_PROFILE_GIT_EXCLUDE_COVERS_DOMAIN_PATH = (
    "OPERATOR_PROFILE_GIT_EXCLUDE_COVERS_DOMAIN_PATH"
)
OPERATOR_PROFILE_DUPLICATE_COMMAND_ID = "OPERATOR_PROFILE_DUPLICATE_COMMAND_ID"
OPERATOR_PROFILE_COMMAND_TEMPLATE_INVALID = "OPERATOR_PROFILE_COMMAND_TEMPLATE_INVALID"
OPERATOR_PROFILE_COMMAND_SHELL_METACHARACTER = (
    "OPERATOR_PROFILE_COMMAND_SHELL_METACHARACTER"
)
OPERATOR_PROFILE_COMMAND_UNKNOWN_PLACEHOLDER = (
    "OPERATOR_PROFILE_COMMAND_UNKNOWN_PLACEHOLDER"
)
OPERATOR_PROFILE_COMMAND_UNUSED_PLACEHOLDER = "OPERATOR_PROFILE_COMMAND_UNUSED_PLACEHOLDER"
OPERATOR_PROFILE_COMMAND_DUPLICATE_PLACEHOLDER = (
    "OPERATOR_PROFILE_COMMAND_DUPLICATE_PLACEHOLDER"
)
OPERATOR_PROFILE_COMMAND_FIRST_ARGUMENT_PLACEHOLDER = (
    "OPERATOR_PROFILE_COMMAND_FIRST_ARGUMENT_PLACEHOLDER"
)
OPERATOR_PROFILE_COMMAND_COMPLETION_BASIS = "OPERATOR_PROFILE_COMMAND_COMPLETION_BASIS"
OPERATOR_PROFILE_EXEC_WITHOUT_COMMANDS = "OPERATOR_PROFILE_EXEC_WITHOUT_COMMANDS"
OPERATOR_PROFILE_DUPLICATE_SMOKE_CHECK_ID = "OPERATOR_PROFILE_DUPLICATE_SMOKE_CHECK_ID"
OPERATOR_PROFILE_SMOKE_PATH_OUTSIDE_DOMAIN = "OPERATOR_PROFILE_SMOKE_PATH_OUTSIDE_DOMAIN"
OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY = "OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY"
OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE = "OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE"
OPERATOR_PROFILE_DUPLICATE_ID = "OPERATOR_PROFILE_DUPLICATE_ID"
OPERATOR_PROFILE_DUPLICATE_SETTINGS_SLOT = "OPERATOR_PROFILE_DUPLICATE_SETTINGS_SLOT"
OPERATOR_PROFILE_ROOT_PATH_INVALID = "OPERATOR_PROFILE_ROOT_PATH_INVALID"
OPERATOR_PROFILE_EXTERNAL_LOG_INSIDE_DOMAIN = (
    "OPERATOR_PROFILE_EXTERNAL_LOG_INSIDE_DOMAIN"
)
OPERATOR_PROFILE_EXTERNAL_LOG_HELPER = "OPERATOR_PROFILE_EXTERNAL_LOG_HELPER"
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
OPERATOR_PATH_OUTSIDE_DOMAIN = "OPERATOR_PATH_OUTSIDE_DOMAIN"

# -------------------------------------------------------------------------------------------------
# Command rendering codes.
# -------------------------------------------------------------------------------------------------

OPERATOR_COMMAND_MISSING_VALUE = "OPERATOR_COMMAND_MISSING_VALUE"
OPERATOR_COMMAND_UNKNOWN_VALUE = "OPERATOR_COMMAND_UNKNOWN_VALUE"
OPERATOR_COMMAND_INVALID_VALUE = "OPERATOR_COMMAND_INVALID_VALUE"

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

_VIOLATION_RE = re.compile(r"OPERATOR_(?:PROFILE|PATH|COMMAND)_[A-Z0-9_]+(?::[^;]+)?")
_SESSION_VIOLATION_RE = re.compile(r"SESSION_FACTS_[A-Z0-9_]+(?::[^;]+)?")
_PLACEHOLDER_TOKEN = re.compile(r"\{([a-z][a-z0-9_]{0,40})\}")
_SHA_RE = re.compile(r"^[0-9a-f]{7,64}$")
_ENTRY_REF_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,255}$")
_GIT_REF_RE = re.compile(r"^[A-Za-z0-9._/-]{1,128}$")
_IDENTIFIER_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_NUMBER_RE = re.compile(r"^[0-9]{1,18}$")
_UNIX_NAME = r"^[a-z_][a-z0-9_.-]{0,31}$"
_SMOKE_ID = r"^[a-z][a-z0-9-]{0,63}$"
_COMMAND_ID = r"^[a-z][a-z0-9-]{0,63}$"
_PLACEHOLDER_NAME = r"^[a-z][a-z0-9_]{0,40}$"
_CAPABILITY_ID = r"^[a-z][a-z0-9_.-]{0,127}$"
_SHELL_METACHARACTERS = frozenset(";|&$`<>()\\*?[]\n\r")
_CONTROL_CHARACTERS = frozenset(chr(code) for code in range(32)) | {"\x7f"}
_PROFILE_PATH_CODES = {
    OPERATOR_PATH_MALFORMED: OPERATOR_PROFILE_PATH_MALFORMED,
    OPERATOR_PATH_TRAVERSAL: OPERATOR_PROFILE_PATH_TRAVERSAL,
    OPERATOR_PATH_OUTSIDE_DOMAIN: OPERATOR_PROFILE_PATH_OUTSIDE_DOMAIN,
}


class OperatorPathError(ValueError):
    """A path that is empty, malformed, traversing or outside the declared domain root."""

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


class OperatorCommandError(ValueError):
    """A command template cannot be rendered with the supplied typed values."""

    def __init__(self, code: str, command_id: str, detail: str = "") -> None:
        self.code = code
        self.command_id = command_id
        suffix = f":{detail}" if detail else ""
        super().__init__(f"{code}:{command_id}{suffix}")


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


def _normalize_domain_root(value: str) -> str:
    absolute, parts = _path_parts(value)
    if not absolute or not parts:
        raise OperatorPathError(OPERATOR_PATH_MALFORMED, value)
    return _join_path(True, parts)


def _normalize_declared_path(value: str) -> str:
    absolute, parts = _path_parts(value)
    return _join_path(absolute, parts)


def _profile_path(value: str) -> str:
    try:
        return _normalize_declared_path(value)
    except OperatorPathError as exc:
        code = _PROFILE_PATH_CODES.get(exc.code, OPERATOR_PROFILE_PATH_MALFORMED)
        raise ValueError(f"{code}:{exc.path}") from exc


def _profile_domain_root(value: str) -> str:
    try:
        return _normalize_domain_root(value)
    except OperatorPathError as exc:
        raise ValueError(f"{OPERATOR_PROFILE_DOMAIN_ROOT_INVALID}:{exc.path}") from exc


def operator_absolute_path(domain_root: str, path: str) -> PurePosixPath:
    """Resolve ``path`` (relative or absolute) and require it inside ``domain_root``.

    Relative paths resolve against the domain root. Absolute paths must be the root itself or a
    descendant. The function raises :class:`OperatorPathError` with a stable code; it never
    normalises ``..`` away, so a traversal attempt is reported instead of silently contained.
    """

    root = PurePosixPath(_normalize_domain_root(domain_root))
    absolute, parts = _path_parts(path)
    candidate = (
        PurePosixPath(_join_path(True, parts)) if absolute else root.joinpath(*parts)
    )
    if candidate == root or root in candidate.parents:
        return candidate
    raise OperatorPathError(OPERATOR_PATH_OUTSIDE_DOMAIN, path)


def operator_path_within(domain_root: str, path: str) -> bool:
    """Whether ``path`` resolves inside ``domain_root``; malformed input is simply not within."""

    try:
        operator_absolute_path(domain_root, path)
    except OperatorPathError:
        return False
    return True


def operator_declared_path(
    domain_root: str,
    domain_path: "OperatorDomainPath | Mapping[str, Any] | str",
) -> PurePosixPath:
    """Resolve one *declared* domain path.

    ``OperatorDomainPath(root=True)`` means the domain root itself and resolves to ``domain_root``;
    every other declaration is an ordinary path bounded by :func:`operator_absolute_path`. Runtime
    values supplied by an agent must never use this helper: they are always plain paths.
    """

    if isinstance(domain_path, str):
        return operator_absolute_path(domain_root, domain_path)
    if isinstance(domain_path, Mapping):
        root = bool(domain_path.get("root"))
        path = str(domain_path.get("path") or "")
    else:
        root = bool(getattr(domain_path, "root", False))
        path = str(getattr(domain_path, "path", ""))
    if root:
        if path != "/":
            raise OperatorPathError(OPERATOR_PATH_MALFORMED, path)
        return PurePosixPath(_normalize_domain_root(domain_root))
    return operator_absolute_path(domain_root, path)


class OperatorTransport(str, Enum):
    """How the plugin reaches the server. The Host never branches on this value."""

    SSH = "ssh"
    SSM = "ssm"


class OperatorPathOperation(str, Enum):
    """Closed operation vocabulary one domain path allows."""

    READ = "read"
    CREATE = "create"
    EDIT = "edit"
    DELETE = "delete"
    EXEC = "exec"


class OperatorUserMode(str, Enum):
    """The Unix user mode a command needs: read-only, read-write or read-write-delete."""

    RO = "ro"
    RW = "rw"
    RWD = "rwd"


class OperatorRole(str, Enum):
    """The fixed consumer's roles. Each maps to an existing manifest capability."""

    OPEN = "open"
    READ = "read"
    WRITE = "write"
    DELETE = "delete"
    EXEC = "exec"
    CLOSE = "close"
    ROLLBACK = "rollback"
    RECONCILE = "reconcile"
    STATUS = "status"


class OperatorSmokeCheckKind(str, Enum):
    """The closed smoke-check vocabulary used by automatic rollback."""

    URL_STATUS = "url_status"
    LOG_NO_NEW_PATTERN = "log_no_new_pattern"
    SERVICE_ACTIVE = "service_active"
    EXTERNAL_LOG_TAIL = "external_log_tail"


class OperatorSettingsSlot(str, Enum):
    """The closed store-value slots a manifest profile may declare.

    A slot is a promise that the installed profile is a template for one owner-edited value.
    ``bind_operator_profile`` fills it from the plugin settings; the unbound value only has to be a
    valid shape so the manifest can be validated before it is installed.
    """

    DOMAIN_ROOT = "domain_root"
    OWNER = "owner"
    GROUP = "group"
    SITE_URLS = "site_urls"
    SERVICE = "service"
    EXTERNAL_LOG = "external_log"



class OperatorPlaceholderType(str, Enum):
    """Typed command placeholders. A value is rendered as one argv element, never through a shell."""

    DOMAIN_ROOT = "domain_root"
    DOMAIN_PATH = "domain_path"
    TEXT = "text"
    IDENTIFIER = "identifier"
    GIT_REF = "git_ref"
    COMMIT_SHA = "commit_sha"
    INTEGER = "integer"


class OperatorDomainPath(BaseModel):
    """One declared path, the closed operations it allows and its onboarding sticky rule."""

    path: str
    operations: list[OperatorPathOperation] = Field(..., min_length=1)
    #: The onboarding script applies the sticky bit so ``-rw`` may delete only its own files.
    sticky: bool = False
    #: ``path`` is the literal ``/`` marker and means ``domain_root`` itself, not the filesystem
    #: root. It exists so a settings-bound profile can declare "the whole configured domain"
    #: without a traversal token such as ``.``.
    root: bool = False

    model_config = {"extra": "forbid"}

    @field_validator("path")
    @classmethod
    def _validate_path(cls, value: str) -> str:
        return _profile_path(value)

    @model_validator(mode="after")
    def _validate_operations(self) -> "OperatorDomainPath":
        if self.root and self.path != "/":
            raise ValueError(f"{OPERATOR_PROFILE_ROOT_PATH_INVALID}:{self.path}")
        if not self.root and self.path == "/":
            raise ValueError(f"{OPERATOR_PROFILE_ROOT_PATH_INVALID}:{self.path}")
        values = [_enum_value(item) for item in self.operations]
        if len(values) != len(set(values)):
            raise ValueError(
                f"{OPERATOR_PROFILE_DUPLICATE_OPERATION}:"
                + ",".join(sorted({item for item in values if values.count(item) > 1}))
            )
        return self


class OperatorOnboarding(BaseModel):
    """Owner and group the onboarding script applies to the domain.

    Per-path sticky rules live in :class:`OperatorDomainPath`; this object only declares the Unix
    owner and group. The Host stores opaque account refs and never builds a user name.
    """

    owner: str = Field(..., pattern=_UNIX_NAME)
    group: str | None = Field(default=None, pattern=_UNIX_NAME)

    model_config = {"extra": "forbid"}


class OperatorCommandPlaceholder(BaseModel):
    """One typed placeholder a command template may use."""

    name: str = Field(..., pattern=_PLACEHOLDER_NAME)
    type: OperatorPlaceholderType

    model_config = {"extra": "forbid"}


def _scan_template(template: str, command_id: str) -> tuple[list[str], list[str]]:
    """Return placeholder names and literal fragments; reject any other brace or control char."""

    names: list[str] = []
    literals: list[str] = []
    buffer: list[str] = []
    index = 0
    while index < len(template):
        character = template[index]
        if character == "{":
            match = _PLACEHOLDER_TOKEN.match(template, index)
            if match is None:
                raise ValueError(f"{OPERATOR_PROFILE_COMMAND_TEMPLATE_INVALID}:{command_id}")
            literals.append("".join(buffer))
            buffer = []
            names.append(match.group(1))
            index = match.end()
        elif character == "}":
            raise ValueError(f"{OPERATOR_PROFILE_COMMAND_TEMPLATE_INVALID}:{command_id}")
        elif character in _CONTROL_CHARACTERS:
            raise ValueError(f"{OPERATOR_PROFILE_COMMAND_TEMPLATE_INVALID}:{command_id}")
        else:
            buffer.append(character)
            index += 1
    literals.append("".join(buffer))
    return names, literals


class OperatorCommand(BaseModel):
    """One exact command the server's sudoers grants.

    ``argv`` is an array, not a shell string. Every dynamic part is a declared typed placeholder;
    the executable is always a literal. ``mode`` names the Unix user mode the command needs and
    ``completion_basis`` is the existing completion vocabulary.
    """

    id: str = Field(..., pattern=_COMMAND_ID)
    argv: list[str] = Field(..., min_length=1, max_length=64)
    placeholders: list[OperatorCommandPlaceholder] = Field(default_factory=list)
    mode: OperatorUserMode
    completion_basis: CompletionBasis

    model_config = {"extra": "forbid"}

    @field_validator("argv")
    @classmethod
    def _validate_argv(cls, value: list[str]) -> list[str]:
        for item in value:
            if not isinstance(item, str) or len(item) > 4_096:
                raise ValueError(
                    f"{OPERATOR_PROFILE_COMMAND_TEMPLATE_INVALID}:argument"
                )
        if not value[0]:
            raise ValueError(f"{OPERATOR_PROFILE_COMMAND_TEMPLATE_INVALID}:executable")
        return value

    @model_validator(mode="after")
    def _validate_command(self) -> "OperatorCommand":
        declared: dict[str, str] = {}
        for placeholder in self.placeholders:
            name = placeholder.name
            if name in declared:
                raise ValueError(
                    f"{OPERATOR_PROFILE_COMMAND_DUPLICATE_PLACEHOLDER}:{self.id}:{name}"
                )
            declared[name] = _enum_value(placeholder.type)

        used: list[str] = []
        for index, argument in enumerate(self.argv):
            names, literals = _scan_template(argument, self.id)
            bad = sorted(set("".join(literals)) & _SHELL_METACHARACTERS)
            if bad:
                raise ValueError(
                    f"{OPERATOR_PROFILE_COMMAND_SHELL_METACHARACTER}:{self.id}"
                )
            if index == 0 and names:
                raise ValueError(
                    f"{OPERATOR_PROFILE_COMMAND_FIRST_ARGUMENT_PLACEHOLDER}:{self.id}"
                )
            used.extend(names)

        unknown = sorted(set(used) - set(declared))
        if unknown:
            raise ValueError(
                f"{OPERATOR_PROFILE_COMMAND_UNKNOWN_PLACEHOLDER}:{self.id}:{unknown[0]}"
            )
        unused = sorted(set(declared) - set(used))
        if unused:
            raise ValueError(
                f"{OPERATOR_PROFILE_COMMAND_UNUSED_PLACEHOLDER}:{self.id}:{unused[0]}"
            )

        if self.mode == OperatorUserMode.RO and self.completion_basis != "provider_outcome":
            raise ValueError(
                f"{OPERATOR_PROFILE_COMMAND_COMPLETION_BASIS}:{self.id}:ro requires provider_outcome"
            )
        if self.mode != OperatorUserMode.RO and self.completion_basis == "prepared_action":
            raise ValueError(
                f"{OPERATOR_PROFILE_COMMAND_COMPLETION_BASIS}:{self.id}:"
                "a command executes, it is not a prepared action"
            )
        return self


def _render_placeholder_value(
    placeholder_type: OperatorPlaceholderType | str,
    value: Any,
    *,
    domain_root: str | None,
    command_id: str,
    name: str,
) -> str:
    placeholder_type = str(getattr(placeholder_type, "value", placeholder_type))
    text = "" if value is None else str(value)
    if placeholder_type == OperatorPlaceholderType.DOMAIN_ROOT.value:
        if domain_root is None:
            raise OperatorCommandError(
                OPERATOR_COMMAND_MISSING_VALUE, command_id, f"{name}:domain_root"
            )
        root = _normalize_domain_root(domain_root)
        if text and text != root:
            raise OperatorCommandError(
                OPERATOR_COMMAND_INVALID_VALUE, command_id, f"{name}:domain_root"
            )
        return root
    if placeholder_type == OperatorPlaceholderType.DOMAIN_PATH.value:
        if domain_root is None:
            raise OperatorCommandError(
                OPERATOR_COMMAND_MISSING_VALUE, command_id, f"{name}:domain_root"
            )
        try:
            return str(operator_absolute_path(domain_root, text))
        except OperatorPathError as exc:
            raise OperatorCommandError(
                OPERATOR_COMMAND_INVALID_VALUE, command_id, f"{name}:{exc.code}"
            ) from exc
    if not text:
        raise OperatorCommandError(OPERATOR_COMMAND_MISSING_VALUE, command_id, name)
    if placeholder_type == OperatorPlaceholderType.TEXT.value:
        if len(text) > 4_096 or any(character in _CONTROL_CHARACTERS for character in text):
            raise OperatorCommandError(OPERATOR_COMMAND_INVALID_VALUE, command_id, name)
        return text
    if placeholder_type == OperatorPlaceholderType.IDENTIFIER.value:
        if not _IDENTIFIER_RE.fullmatch(text):
            raise OperatorCommandError(OPERATOR_COMMAND_INVALID_VALUE, command_id, name)
        return text
    if placeholder_type == OperatorPlaceholderType.GIT_REF.value:
        if (
            not _GIT_REF_RE.fullmatch(text)
            or text.startswith("-")
            or ".." in text
            or "@{" in text
        ):
            raise OperatorCommandError(OPERATOR_COMMAND_INVALID_VALUE, command_id, name)
        return text
    if placeholder_type == OperatorPlaceholderType.COMMIT_SHA.value:
        if not _SHA_RE.fullmatch(text):
            raise OperatorCommandError(OPERATOR_COMMAND_INVALID_VALUE, command_id, name)
        return text
    if placeholder_type == OperatorPlaceholderType.INTEGER.value:
        if not _NUMBER_RE.fullmatch(text):
            raise OperatorCommandError(OPERATOR_COMMAND_INVALID_VALUE, command_id, name)
        return text
    raise OperatorCommandError(OPERATOR_COMMAND_INVALID_VALUE, command_id, name)


def render_operator_argv(
    command: OperatorCommand | Mapping[str, Any],
    values: Mapping[str, Any] | None = None,
    *,
    domain_root: str | None = None,
) -> list[str]:
    """Render one validated command to exact argv with typed placeholders.

    ``domain_root`` fills ``domain_root`` placeholders and bounds every ``domain_path`` value. Every
    other placeholder must be supplied in ``values``. Unknown values, missing values and values that
    do not match their declared type raise :class:`OperatorCommandError`; error messages name the
    command and placeholder, never the value.
    """

    if not isinstance(command, OperatorCommand):
        command = OperatorCommand.model_validate(command)
    supplied = dict(values or {})
    declared = {item.name: _enum_value(item.type) for item in command.placeholders}
    unknown = sorted(set(supplied) - set(declared))
    if unknown:
        raise OperatorCommandError(OPERATOR_COMMAND_UNKNOWN_VALUE, command.id, unknown[0])

    rendered: list[str] = []
    for argument in command.argv:
        def replace(match: re.Match[str]) -> str:
            name = match.group(1)
            placeholder_type = declared[name]
            if name not in supplied:
                if str(placeholder_type) != OperatorPlaceholderType.DOMAIN_ROOT.value:
                    raise OperatorCommandError(
                        OPERATOR_COMMAND_MISSING_VALUE, command.id, name
                    )
                value: Any = None
            else:
                value = supplied[name]
            return _render_placeholder_value(
                placeholder_type,
                value,
                domain_root=domain_root,
                command_id=command.id,
                name=name,
            )

        rendered.append(_PLACEHOLDER_TOKEN.sub(replace, argument))
    return rendered


class OperatorGitSpec(BaseModel):
    """The git baseline recorded at open and the paths the entry never commits."""

    baseline: str = "HEAD"
    excludes: list[str] = Field(default_factory=list)

    model_config = {"extra": "forbid"}

    @field_validator("baseline")
    @classmethod
    def _validate_baseline(cls, value: str) -> str:
        if (
            not _GIT_REF_RE.fullmatch(value)
            or value.startswith("-")
            or ".." in value
            or "@{" in value
        ):
            raise ValueError("git baseline must be a safe git ref")
        return value

    @field_validator("excludes")
    @classmethod
    def _validate_excludes(cls, value: list[str]) -> list[str]:
        return [_profile_path(item) for item in value]


class OperatorRoleMap(BaseModel):
    """The fixed consumer's role map. Every value names a declared manifest capability."""

    open: str = Field(..., pattern=_CAPABILITY_ID)
    read: str = Field(..., pattern=_CAPABILITY_ID)
    write: str = Field(..., pattern=_CAPABILITY_ID)
    delete: str = Field(..., pattern=_CAPABILITY_ID)
    exec: str = Field(..., pattern=_CAPABILITY_ID)
    close: str = Field(..., pattern=_CAPABILITY_ID)
    rollback: str = Field(..., pattern=_CAPABILITY_ID)
    reconcile: str = Field(..., pattern=_CAPABILITY_ID)
    status: str = Field(..., pattern=_CAPABILITY_ID)

    model_config = {"extra": "forbid"}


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
    """A log file that must show no new match of ``pattern`` since the baseline."""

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
    service: str = Field(..., pattern=r"^[A-Za-z0-9][A-Za-z0-9@_.:-]{0,127}$")

    model_config = {"extra": "forbid"}


class OperatorExternalLogTailCheck(BaseModel):
    """A log outside the domain, read only through one fixed, argument-free helper.

    The helper is a declared command with no placeholders. It hard-codes the exact file and the
    fixed tail window at onboarding time; the plugin cannot ask it for another file or an offset.
    Baseline comparison happens in the plugin from the helper's size and tail.
    """

    id: str = Field(..., pattern=_SMOKE_ID)
    kind: Literal["external_log_tail"]
    path: str
    pattern: str
    helper_command: str = Field(..., pattern=_COMMAND_ID)
    window_bytes: int = Field(default=1_048_576, ge=1_024, le=16_777_216)

    model_config = {"extra": "forbid"}

    @field_validator("path")
    @classmethod
    def _validate_path(cls, value: str) -> str:
        absolute, parts = _path_parts(value)
        if not absolute or not parts:
            raise ValueError(f"{OPERATOR_PROFILE_PATH_MALFORMED}:{value}")
        return _join_path(True, parts)

    @field_validator("pattern")
    @classmethod
    def _validate_pattern(cls, value: str) -> str:
        if not value.strip() or len(value) > 500:
            raise ValueError("smoke check pattern must contain from 1 to 500 characters")
        if any(character in _CONTROL_CHARACTERS for character in value):
            raise ValueError("smoke check pattern must not contain control characters")
        return value


#: Typed smoke checks, discriminated by ``kind``.
OperatorSmokeCheck = Annotated[
    Union[
        OperatorUrlStatusCheck,
        OperatorLogNoNewPatternCheck,
        OperatorServiceActiveCheck,
        OperatorExternalLogTailCheck,
    ],
    Field(discriminator="kind"),
]


class OperatorProfile(BaseModel):
    """One declared server domain in a plugin manifest.

    The profile is the ceiling the store grant is approved against. It declares paths and closed
    operations, exact commands, smoke checks, git handling, the claims directory and the role map.
    The Host stores :meth:`fingerprint`; a profile change makes the grant stale until re-approved.
    """

    id: str = Field(..., pattern=r"^[a-z][a-z0-9-]{0,63}$")
    #: Business domain of the changes (a known root or a provider subdomain).
    domain_ref: str
    transports: list[OperatorTransport] = Field(..., min_length=1)
    #: Absolute POSIX path that bounds every declared path and runtime path value.
    domain_root: str
    #: Store values the installed profile declares as owner-edited settings. The declared values
    #: above/below remain shape templates; ``bind_operator_profile`` fills them from settings.
    settings_slots: list[OperatorSettingsSlot] = Field(default_factory=list)
    domain_paths: list[OperatorDomainPath] = Field(..., min_length=1)
    #: Caches and temporaries where ``-rw`` may delete freely; each must be inside a domain path.
    disposable_paths: list[str] = Field(default_factory=list)
    onboarding: OperatorOnboarding
    commands: list[OperatorCommand] = Field(default_factory=list)
    smoke_checks: list[OperatorSmokeCheck] = Field(default_factory=list)
    git: OperatorGitSpec
    #: Per-file atomic claims live here; it must be inside the domain and excluded from git.
    claims_dir: str = ".nutria/claims"
    roles: OperatorRoleMap

    model_config = {"extra": "forbid"}

    @field_validator("domain_ref")
    @classmethod
    def _validate_domain_ref(cls, value: str) -> str:
        if not is_valid_domain(value):
            raise ValueError(f"{OPERATOR_PROFILE_INVALID_DOMAIN_REF}:{value}")
        return value

    @field_validator("domain_root")
    @classmethod
    def _validate_domain_root(cls, value: str) -> str:
        return _profile_domain_root(value)

    @field_validator("disposable_paths")
    @classmethod
    def _validate_disposable_paths(cls, value: list[str]) -> list[str]:
        return [_profile_path(item) for item in value]

    @field_validator("claims_dir")
    @classmethod
    def _validate_claims_dir(cls, value: str) -> str:
        return _profile_path(value)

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

        path_names = [item.path for item in self.domain_paths]
        duplicates = sorted({item for item in path_names if path_names.count(item) > 1})
        violations.extend(f"{OPERATOR_PROFILE_DUPLICATE_PATH}:{item}" for item in duplicates)

        disposable_names = list(self.disposable_paths)
        duplicates = sorted(
            {item for item in disposable_names if disposable_names.count(item) > 1}
        )
        violations.extend(
            f"{OPERATOR_PROFILE_DUPLICATE_DISPOSABLE_PATH}:{item}" for item in duplicates
        )

        command_ids = [item.id for item in self.commands]
        duplicates = sorted({item for item in command_ids if command_ids.count(item) > 1})
        violations.extend(
            f"{OPERATOR_PROFILE_DUPLICATE_COMMAND_ID}:{item}" for item in duplicates
        )

        smoke_ids = [item.id for item in self.smoke_checks]
        duplicates = sorted({item for item in smoke_ids if smoke_ids.count(item) > 1})
        violations.extend(
            f"{OPERATOR_PROFILE_DUPLICATE_SMOKE_CHECK_ID}:{item}" for item in duplicates
        )

        absolute_paths: dict[str, PurePosixPath] = {}
        for item in self.domain_paths:
            try:
                absolute_paths[item.path] = operator_declared_path(self.domain_root, item)
            except OperatorPathError as exc:
                code = _PROFILE_PATH_CODES.get(exc.code, OPERATOR_PROFILE_PATH_MALFORMED)
                violations.append(f"{code}:{exc.path}")

        excludes: list[PurePosixPath] = []
        for item in self.git.excludes:
            try:
                excludes.append(operator_absolute_path(self.domain_root, item))
            except OperatorPathError as exc:
                code = _PROFILE_PATH_CODES.get(exc.code, OPERATOR_PROFILE_PATH_MALFORMED)
                violations.append(
                    f"{OPERATOR_PROFILE_GIT_EXCLUDE_OUTSIDE_DOMAIN}:{exc.path}"
                    if code == OPERATOR_PROFILE_PATH_OUTSIDE_DOMAIN
                    else f"{code}:{exc.path}"
                )

        root = PurePosixPath(_normalize_domain_root(self.domain_root))
        for domain_path in absolute_paths.values():
            for exclude in excludes:
                if exclude == domain_path or exclude in domain_path.parents:
                    violations.append(
                        f"{OPERATOR_PROFILE_GIT_EXCLUDE_COVERS_DOMAIN_PATH}:"
                        f"{exclude.relative_to(root).as_posix()}"
                    )

        try:
            claims = operator_absolute_path(self.domain_root, self.claims_dir)
        except OperatorPathError as exc:
            claims = None
            violations.append(
                f"{OPERATOR_PROFILE_CLAIMS_DIR_OUTSIDE_DOMAIN}:{exc.path}"
            )
        if claims is not None:
            if claims == root:
                violations.append(
                    f"{OPERATOR_PROFILE_CLAIMS_DIR_OUTSIDE_DOMAIN}:{self.claims_dir}"
                )
            elif not any(
                exclude == claims or exclude in claims.parents for exclude in excludes
            ):
                violations.append(
                    f"{OPERATOR_PROFILE_CLAIMS_DIR_NOT_EXCLUDED}:{self.claims_dir}"
                )

        for item in self.disposable_paths:
            try:
                disposable = operator_absolute_path(self.domain_root, item)
            except OperatorPathError as exc:
                code = _PROFILE_PATH_CODES.get(exc.code, OPERATOR_PROFILE_PATH_MALFORMED)
                violations.append(f"{code}:{exc.path}")
                continue
            inside = any(
                disposable != domain_path and domain_path in disposable.parents
                for domain_path in absolute_paths.values()
            )
            if not inside:
                violations.append(
                    f"{OPERATOR_PROFILE_DISPOSABLE_NOT_IN_DOMAIN}:{item}"
                )
            if claims is not None and (
                disposable in claims.parents
                or claims == disposable
                or claims in disposable.parents
            ):
                violations.append(
                    f"{OPERATOR_PROFILE_DISPOSABLE_OVERLAPS_CLAIMS}:{item}"
                )

        for check in self.smoke_checks:
            if isinstance(check, OperatorLogNoNewPatternCheck):
                try:
                    operator_absolute_path(self.domain_root, check.path)
                except OperatorPathError as exc:
                    violations.append(
                        f"{OPERATOR_PROFILE_SMOKE_PATH_OUTSIDE_DOMAIN}:{exc.path}"
                    )
            elif isinstance(check, OperatorExternalLogTailCheck):
                if operator_path_within(self.domain_root, check.path):
                    violations.append(
                        f"{OPERATOR_PROFILE_EXTERNAL_LOG_INSIDE_DOMAIN}:{check.path}"
                    )
                helper = next(
                    (item for item in self.commands if item.id == check.helper_command),
                    None,
                )
                if (
                    helper is None
                    or helper.placeholders
                    or str(helper.mode.value) != OperatorUserMode.RO.value
                ):
                    violations.append(
                        f"{OPERATOR_PROFILE_EXTERNAL_LOG_HELPER}:{check.helper_command}"
                    )

        declared_slots = {str(item) for item in settings_slots}
        if "site_urls" in declared_slots and not any(
            isinstance(item, OperatorUrlStatusCheck) for item in self.smoke_checks
        ):
            violations.append(f"{OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED}:site_urls")
        if "service" in declared_slots and not any(
            isinstance(item, OperatorServiceActiveCheck) for item in self.smoke_checks
        ):
            violations.append(f"{OPERATOR_PROFILE_SETTINGS_SLOT_UNUSED}:service")

        if not self.commands and any(
            OperatorPathOperation.EXEC in item.operations for item in self.domain_paths
        ):
            violations.append(OPERATOR_PROFILE_EXEC_WITHOUT_COMMANDS)

        if violations:
            raise ValueError("; ".join(dict.fromkeys(violations)))
        return self

    def sticky_paths(self) -> list[str]:
        """The declared paths where the onboarding script applies the sticky bit."""

        return [item.path for item in self.domain_paths if item.sticky]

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


def _settings_domain_root(settings: Mapping[str, Any]) -> str:
    slot = OperatorSettingsSlot.DOMAIN_ROOT.value
    try:
        return _normalize_domain_root(_settings_text(settings, slot))
    except OperatorPathError as exc:
        raise _binding_error(slot) from exc


def _settings_unix_name(settings: Mapping[str, Any], slot: str) -> str:
    text = _settings_text(settings, slot)
    if not re.fullmatch(_UNIX_NAME, text):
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
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9@_.:-]{0,127}", text):
        raise _binding_error(slot)
    return text


def _settings_external_log(settings: Mapping[str, Any]) -> str | None:
    slot = OperatorSettingsSlot.EXTERNAL_LOG.value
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
        absolute, parts = _path_parts(text)
        if not absolute or not parts:
            raise OperatorPathError(OPERATOR_PATH_MALFORMED, text)
        return _join_path(True, parts)
    except OperatorPathError as exc:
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

    ``domain_root`` (absolute path), ``owner``/``group`` (UNIX names), ``site_urls`` (1-20 absolute
    http(s) URLs), ``service`` (systemd unit) and ``external_log`` (absolute file outside the domain,
    or ``None`` to disable the external-log check).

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
    if OperatorSettingsSlot.DOMAIN_ROOT.value in slots:
        data["domain_root"] = _settings_domain_root(settings)
    if OperatorSettingsSlot.OWNER.value in slots:
        data.setdefault("onboarding", {})["owner"] = _settings_unix_name(
            settings, OperatorSettingsSlot.OWNER.value
        )
    if OperatorSettingsSlot.GROUP.value in slots:
        data.setdefault("onboarding", {})["group"] = _settings_unix_name(
            settings, OperatorSettingsSlot.GROUP.value
        )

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

    if OperatorSettingsSlot.EXTERNAL_LOG.value in slots:
        external_log = _settings_external_log(settings)
        if external_log is None:
            checks = [
                item for item in checks if item.get("kind") != "external_log_tail"
            ]
        else:
            for item in checks:
                if item.get("kind") == "external_log_tail":
                    item["path"] = external_log

    data["smoke_checks"] = checks
    try:
        return OperatorProfile.model_validate(data)
    except ValidationError as exc:
        raise OperatorProfileBindingError(
            _extract_codes(exc, _VIOLATION_RE, OPERATOR_PROFILE_BINDING_INVALID)
        ) from exc


def _canonical_profile_payload(profile: OperatorProfile) -> dict[str, Any]:
    """Profile dump that keeps 0.12.0 fingerprints for profiles without the new defaults."""

    data = profile.model_dump(mode="json", exclude_none=True)
    if not data.get("settings_slots"):
        data.pop("settings_slots", None)
    for item in data.get("domain_paths") or ():
        if item.get("root") is False:
            item.pop("root", None)
    return data


def _structural_payload(profile: OperatorProfile) -> dict[str, Any]:
    data = _canonical_profile_payload(profile)
    slots = {_enum_value(item) for item in profile.settings_slots}
    if not slots:
        return data
    if OperatorSettingsSlot.DOMAIN_ROOT.value in slots:
        data["domain_root"] = f"/{_SETTINGS_MARKER}/domain_root"
    onboarding = data.get("onboarding") or {}
    if OperatorSettingsSlot.OWNER.value in slots:
        onboarding["owner"] = f"{_SETTINGS_MARKER}_owner"
    if OperatorSettingsSlot.GROUP.value in slots:
        onboarding["group"] = f"{_SETTINGS_MARKER}_group"
    data["onboarding"] = onboarding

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
    if OperatorSettingsSlot.EXTERNAL_LOG.value in slots:
        for item in checks:
            if item.get("kind") == "external_log_tail":
                item["path"] = f"/{_SETTINGS_MARKER}/external_log"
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
    in this bounded receipt. ``commit_sha`` and ``previous_commit`` travel together. A rollback
    entry names the entry whose commit it reverted and its own commit; ``automatic`` says whether the
    grant's ``auto_rollback`` decided it. ``reconciliation_ref`` mirrors an accepted command.
    """

    entry_ref: str
    files: SessionFileCounts = Field(default_factory=SessionFileCounts)
    diff_artifact_ref: str | None = Field(default=None, max_length=512)
    diff_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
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
# Conformance vectors.
# -------------------------------------------------------------------------------------------------

#: Path cases: ``absolute`` is the exact resolved path, or ``violation`` the expected error code.
OPERATOR_PATH_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "relative_path_inside_the_domain",
        "domain_root": "/var/www/nutrivip",
        "path": "wp-content/themes/nutrivip-child",
        "absolute": "/var/www/nutrivip/wp-content/themes/nutrivip-child",
    },
    {
        "name": "absolute_path_inside_the_domain",
        "domain_root": "/var/www/nutrivip",
        "path": "/var/www/nutrivip/wp-content/debug.log",
        "absolute": "/var/www/nutrivip/wp-content/debug.log",
    },
    {
        "name": "parent_traversal_is_rejected",
        "domain_root": "/var/www/nutrivip",
        "path": "wp-content/themes/../../wp-config.php",
        "violation": OPERATOR_PATH_TRAVERSAL,
    },
    {
        "name": "absolute_path_outside_the_domain_is_rejected",
        "domain_root": "/var/www/nutrivip",
        "path": "/var/www/another-store/wp-content",
        "violation": OPERATOR_PATH_OUTSIDE_DOMAIN,
    },
    {
        "name": "sibling_prefix_is_not_the_domain",
        "domain_root": "/var/www/nutrivip",
        "path": "/var/www/nutrivip-other/wp-content",
        "violation": OPERATOR_PATH_OUTSIDE_DOMAIN,
    },
    {
        "name": "empty_path_is_rejected",
        "domain_root": "/var/www/nutrivip",
        "path": "",
        "violation": OPERATOR_PATH_MALFORMED,
    },
    {
        "name": "double_slash_is_rejected",
        "domain_root": "/var/www/nutrivip",
        "path": "wp-content//themes",
        "violation": OPERATOR_PATH_MALFORMED,
    },
    {
        "name": "backslash_is_not_a_path_separator",
        "domain_root": "/var/www/nutrivip",
        "path": "wp-content\\themes",
        "violation": OPERATOR_PATH_MALFORMED,
    },
)

_OPERATOR_VECTOR_CAPABILITIES: dict[str, Any] = {
    "wp.theme.read": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "wp.theme.write": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "wp.theme.delete": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "wp.operator.exec": {"requirements": {"audience": ["private_internal", "team_internal"]}},
    "wp.operator.lifecycle": {
        "requirements": {"audience": ["private_internal", "team_internal"]}
    },
    "wp.operator.status": {
        "requirements": {"audience": ["private_internal", "team_internal"]}
    },
}


def _operator_profile_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": "wp-child-theme",
        "domain_ref": "content.wordpress",
        "transports": ["ssh"],
        "domain_root": "/var/www/nutrivip",
        "domain_paths": [
            {
                "path": "wp-content/themes/nutrivip-child",
                "operations": ["read", "create", "edit", "delete", "exec"],
                "sticky": True,
            }
        ],
        "disposable_paths": ["wp-content/themes/nutrivip-child/.cache"],
        "onboarding": {"owner": "www-data", "group": "www-data"},
        "commands": [
            {
                "id": "git-status",
                "argv": ["git", "-C", "{domain}", "status", "--porcelain"],
                "placeholders": [{"name": "domain", "type": "domain_root"}],
                "mode": "ro",
                "completion_basis": "provider_outcome",
            },
            {
                "id": "git-commit",
                "argv": ["git", "-C", "{domain}", "commit", "-m", "{message}"],
                "placeholders": [
                    {"name": "domain", "type": "domain_root"},
                    {"name": "message", "type": "text"},
                ],
                "mode": "rw",
                "completion_basis": "confirmed_mutation",
            },
        ],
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
        "git": {"baseline": "HEAD", "excludes": [".nutria", ".cache"]},
        "claims_dir": ".nutria/claims",
        "roles": {
            "open": "wp.operator.lifecycle",
            "read": "wp.theme.read",
            "write": "wp.theme.write",
            "delete": "wp.theme.delete",
            "exec": "wp.operator.exec",
            "close": "wp.operator.lifecycle",
            "rollback": "wp.operator.lifecycle",
            "reconcile": "wp.operator.status",
            "status": "wp.operator.status",
        },
    }
    payload.update(overrides)
    return payload


def _with_commands(
    *commands: dict[str, Any],
) -> list[dict[str, Any]]:
    return list(commands)


#: Profile cases: ``violations`` is the exact result of :func:`check_operator_profile`.
OPERATOR_PROFILE_CONFORMANCE_VECTORS: tuple[dict[str, Any], ...] = (
    {
        "name": "valid_child_theme_profile",
        "profile": _operator_profile_payload(),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [],
    },
    {
        "name": "duplicate_command_ids_are_rejected",
        "profile": _operator_profile_payload(
            commands=_with_commands(
                _operator_profile_payload()["commands"][0],
                _operator_profile_payload()["commands"][0],
            )
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DUPLICATE_COMMAND_ID:git-status"],
    },
    {
        "name": "shell_metacharacters_in_templates_are_rejected",
        "profile": _operator_profile_payload(
            commands=[
                {
                    "id": "bad-command",
                    "argv": ["git", "-C", "{domain}", "status", ";", "rm", "-rf"],
                    "placeholders": [{"name": "domain", "type": "domain_root"}],
                    "mode": "ro",
                    "completion_basis": "provider_outcome",
                }
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_COMMAND_SHELL_METACHARACTER:bad-command"],
    },
    {
        "name": "unknown_placeholders_are_rejected",
        "profile": _operator_profile_payload(
            commands=[
                {
                    "id": "unknown-placeholder",
                    "argv": ["git", "-C", "{domain}", "status", "{unknown}"],
                    "placeholders": [{"name": "domain", "type": "domain_root"}],
                    "mode": "ro",
                    "completion_basis": "provider_outcome",
                }
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_COMMAND_UNKNOWN_PLACEHOLDER:unknown-placeholder:unknown"],
    },
    {
        "name": "unused_placeholders_are_rejected",
        "profile": _operator_profile_payload(
            commands=[
                {
                    "id": "unused-placeholder",
                    "argv": ["git", "-C", "{domain}", "status"],
                    "placeholders": [
                        {"name": "domain", "type": "domain_root"},
                        {"name": "message", "type": "text"},
                    ],
                    "mode": "ro",
                    "completion_basis": "provider_outcome",
                }
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_COMMAND_UNUSED_PLACEHOLDER:unused-placeholder:message"],
    },
    {
        "name": "path_traversal_is_rejected",
        "profile": _operator_profile_payload(
            domain_paths=[
                {
                    "path": "../wp-config.php",
                    "operations": ["read"],
                }
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_PATH_TRAVERSAL:../wp-config.php"],
    },
    {
        "name": "absolute_path_outside_the_domain_is_rejected",
        "profile": _operator_profile_payload(
            domain_paths=[
                {
                    "path": "/var/www/another-store/wp-content",
                    "operations": ["read"],
                }
            ],
            disposable_paths=[],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [
            "OPERATOR_PROFILE_PATH_OUTSIDE_DOMAIN:/var/www/another-store/wp-content"
        ],
    },
    {
        "name": "disposable_path_must_be_inside_a_domain_path",
        "profile": _operator_profile_payload(
            disposable_paths=["wp-content/uploads/cache"]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_DISPOSABLE_NOT_IN_DOMAIN:wp-content/uploads/cache"],
    },
    {
        "name": "claims_directory_must_be_excluded_from_git",
        "profile": _operator_profile_payload(
            git={"baseline": "HEAD", "excludes": [".cache"]}
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_CLAIMS_DIR_NOT_EXCLUDED:.nutria/claims"],
    },
    {
        "name": "git_exclude_cannot_cover_a_domain_path",
        "profile": _operator_profile_payload(
            git={"baseline": "HEAD", "excludes": [".nutria", "wp-content"]}
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_GIT_EXCLUDE_COVERS_DOMAIN_PATH:wp-content"],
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
        "violations": [
            "OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY:read:wp.theme.unknown"
        ],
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
        "name": "read_only_commands_use_provider_outcome",
        "profile": _operator_profile_payload(
            commands=[
                {
                    "id": "git-status",
                    "argv": ["git", "-C", "{domain}", "status"],
                    "placeholders": [{"name": "domain", "type": "domain_root"}],
                    "mode": "ro",
                    "completion_basis": "verified_readback",
                }
            ]
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [
            "OPERATOR_PROFILE_COMMAND_COMPLETION_BASIS:git-status:ro requires provider_outcome"
        ],
    },
    {
        "name": "exec_operation_requires_commands",
        "profile": _operator_profile_payload(commands=[]),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_EXEC_WITHOUT_COMMANDS"],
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
        "name": "root_domain_path_means_the_configured_root",
        "profile": _operator_profile_payload(
            domain_paths=[
                {
                    "path": "/",
                    "root": True,
                    "operations": ["read", "create", "edit", "delete", "exec"],
                    "sticky": True,
                }
            ],
            disposable_paths=[".cache"],
            git={"baseline": "HEAD", "excludes": [".nutria", ".cache"]},
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [],
    },
    {
        "name": "root_marker_requires_the_explicit_flag",
        "profile": _operator_profile_payload(
            domain_paths=[{"path": "/", "operations": ["read"]}],
            disposable_paths=[],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_ROOT_PATH_INVALID:/"],
    },
    {
        "name": "external_log_check_must_be_outside_the_domain",
        "profile": _operator_profile_payload(
            commands=[
                *_operator_profile_payload()["commands"],
                {
                    "id": "log-helper",
                    "argv": ["/usr/local/lib/nutria-operator/log-helper"],
                    "mode": "ro",
                    "completion_basis": "provider_outcome",
                },
            ],
            smoke_checks=[
                {
                    "id": "php-fatal",
                    "kind": "external_log_tail",
                    "path": "/var/www/nutrivip/wp-content/debug.log",
                    "pattern": "PHP Fatal error",
                    "helper_command": "log-helper",
                }
            ],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": [
            "OPERATOR_PROFILE_EXTERNAL_LOG_INSIDE_DOMAIN:"
            "/var/www/nutrivip/wp-content/debug.log"
        ],
    },
    {
        "name": "external_log_check_requires_a_fixed_helper_command",
        "profile": _operator_profile_payload(
            smoke_checks=[
                {
                    "id": "php-fatal",
                    "kind": "external_log_tail",
                    "path": "/var/log/php-fpm.log",
                    "pattern": "PHP Fatal error",
                    "helper_command": "missing-helper",
                }
            ],
        ),
        "capabilities": _OPERATOR_VECTOR_CAPABILITIES,
        "violations": ["OPERATOR_PROFILE_EXTERNAL_LOG_HELPER:missing-helper"],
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
