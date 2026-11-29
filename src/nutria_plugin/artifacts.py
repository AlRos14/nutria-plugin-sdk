"""Files as capability input and output.

An ``artifact`` input or output that declares an :class:`~nutria_plugin.capabilities.ArtifactSpec`
carries file bytes:

* **input**: the agent supplies only a World artifact reference (or a list of them when the input
  declares ``many``). The Host resolves it inside the turn's authorized scope and passes the plugin
  ``{artifact_ref, sha256, media_type, byte_size, name, content_base64}``, or a list of those
  objects, for the current call only. A prepared action freezes the descriptor (the same object
  without ``content_base64``), never the bytes.
* **output**: the plugin returns ``{name, media_type, byte_size, sha256, content_base64}`` (one object,
  or a list when ``many``). The Host verifies it, stores it in the World with the turn's audience and
  gives the model only the reference.

Without a spec an ``artifact`` input or output stays a plain World reference, as before 0.9.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from collections.abc import Iterable, Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .capabilities import MAX_ARTIFACT_BYTES, ArtifactSpec

_MEDIA_TYPE_PATTERN = re.compile(r"^[a-z0-9!#$&^_.+-]+/[a-z0-9!#$&^_.+-]+$")
_SHA256_PATTERN = r"^[0-9a-f]{64}$"
_CONTENT_FIELD = "content_base64"

ARTIFACT_MISSING_CONTENT = "ARTIFACT_MISSING_CONTENT"
ARTIFACT_SHA256_MISMATCH = "ARTIFACT_SHA256_MISMATCH"
ARTIFACT_SIZE_MISMATCH = "ARTIFACT_SIZE_MISMATCH"
ARTIFACT_TOO_LARGE = "ARTIFACT_TOO_LARGE"
ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED = "ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED"
ARTIFACT_MALFORMED = "ARTIFACT_MALFORMED"
ARTIFACT_TOO_MANY = "ARTIFACT_TOO_MANY"
ARTIFACT_TOTAL_TOO_LARGE = "ARTIFACT_TOTAL_TOO_LARGE"

ArtifactErrorCode = Literal[
    "ARTIFACT_MISSING_CONTENT",
    "ARTIFACT_SHA256_MISMATCH",
    "ARTIFACT_SIZE_MISMATCH",
    "ARTIFACT_TOO_LARGE",
    "ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED",
    "ARTIFACT_MALFORMED",
    "ARTIFACT_TOO_MANY",
    "ARTIFACT_TOTAL_TOO_LARGE",
]


class ArtifactFile(BaseModel):
    """Content-free facts about one file: what an output object carries besides its bytes."""

    name: str = Field(..., min_length=1, max_length=255)
    media_type: str = Field(..., pattern=_MEDIA_TYPE_PATTERN.pattern)
    byte_size: int = Field(..., ge=0, le=MAX_ARTIFACT_BYTES)
    sha256: str = Field(..., pattern=_SHA256_PATTERN)

    model_config = {"extra": "forbid", "strict": True}


class ArtifactDescriptor(ArtifactFile):
    """An input file as frozen in a prepared action: the World reference plus its file facts."""

    artifact_ref: str = Field(..., min_length=1, max_length=2_048)


class ArtifactPayload(ArtifactDescriptor):
    """A verified input file with its decoded bytes, for the current call only."""

    content: bytes


class ArtifactError(ValueError):
    """A file argument or output that breaks the contract. ``code`` is stable."""

    def __init__(self, code: ArtifactErrorCode, message: str) -> None:
        self._code = code
        super().__init__(message)

    @property
    def code(self) -> ArtifactErrorCode:
        return self._code


def media_type_accepted(media_type: str, accepted: Iterable[str]) -> bool:
    """Whether an exact MIME type matches one accepted exact type or major wildcard (``image/*``)."""

    actual = str(media_type or "").strip().lower()
    if not _MEDIA_TYPE_PATTERN.fullmatch(actual):
        return False
    major = actual.split("/", 1)[0]
    choices = [accepted] if isinstance(accepted, str) else accepted
    return any(str(item or "").strip().lower() in (actual, f"{major}/*") for item in choices)


def artifact_descriptor(value: Any) -> dict[str, Any]:
    """The frozen form of an input file: the value without ``content_base64``, validated."""

    if isinstance(value, BaseModel):
        raw = value.model_dump(mode="python")
    elif isinstance(value, Mapping):
        raw = dict(value)
    else:
        raise ArtifactError(ARTIFACT_MALFORMED, "artifact descriptor must be an object")
    raw.pop(_CONTENT_FIELD, None)
    raw.pop("content", None)
    try:
        return ArtifactDescriptor.model_validate(raw).model_dump()
    except ValidationError as exc:
        raise ArtifactError(ARTIFACT_MALFORMED, "artifact descriptor is malformed") from exc


def _spec(spec: ArtifactSpec | Mapping[str, Any]) -> ArtifactSpec:
    return spec if isinstance(spec, ArtifactSpec) else ArtifactSpec.model_validate(spec)


def _verified_content(value: Mapping[str, Any], facts: ArtifactFile, spec: ArtifactSpec) -> bytes:
    """Decode ``content_base64`` and check it against the declared facts and the spec."""

    if _CONTENT_FIELD not in value:
        raise ArtifactError(ARTIFACT_MISSING_CONTENT, "artifact is missing content_base64")
    encoded = value.get(_CONTENT_FIELD)
    if not isinstance(encoded, str):
        raise ArtifactError(ARTIFACT_MALFORMED, "artifact content_base64 must be a string")
    try:
        content = base64.b64decode(encoded.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error, ValueError) as exc:
        raise ArtifactError(ARTIFACT_MALFORMED, "artifact content_base64 is malformed") from exc
    if base64.b64encode(content).decode("ascii") != encoded:
        raise ArtifactError(ARTIFACT_MALFORMED, "artifact content_base64 is not canonical")
    if not media_type_accepted(facts.media_type, spec.media_types):
        raise ArtifactError(
            ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED, "artifact media_type is not accepted by the spec"
        )
    if facts.byte_size > spec.max_bytes or len(content) > spec.max_bytes:
        raise ArtifactError(ARTIFACT_TOO_LARGE, "artifact exceeds the declared max_bytes")
    if len(content) != facts.byte_size:
        raise ArtifactError(ARTIFACT_SIZE_MISMATCH, "artifact byte_size does not match its content")
    if hashlib.sha256(content).hexdigest() != facts.sha256:
        raise ArtifactError(ARTIFACT_SHA256_MISMATCH, "artifact sha256 does not match its content")
    return content


def read_artifact_argument(value: Any, spec: ArtifactSpec | Mapping[str, Any]) -> ArtifactPayload:
    """Verify a Host-resolved file argument and return its bytes. Call it before any effect."""

    if not isinstance(value, Mapping):
        raise ArtifactError(ARTIFACT_MALFORMED, "artifact argument must be an object")
    descriptor = ArtifactDescriptor.model_validate(artifact_descriptor(value))
    content = _verified_content(value, descriptor, _spec(spec))
    return ArtifactPayload(**descriptor.model_dump(), content=content)


def _artifact_sequence(values: Any) -> list[Any]:
    """A list-valued artifact argument; a single object or a string is malformed here."""
    if (
        isinstance(values, Mapping)
        or isinstance(values, str | bytes | bytearray)
        or not isinstance(values, Iterable)
    ):
        raise ArtifactError(ARTIFACT_MALFORMED, "artifact arguments must be a list")
    return list(values)


def read_artifact_arguments(
    values: Any, spec: ArtifactSpec | Mapping[str, Any]
) -> list[ArtifactPayload]:
    """Verify every file of a list-valued artifact input. Call it before any effect.

    Each element is checked with :func:`read_artifact_argument`; the list must not exceed the spec's
    ``max_items`` nor, when set, its ``max_total_bytes``.
    """

    resolved = _spec(spec)
    items = _artifact_sequence(values)
    if len(items) > resolved.max_items:
        raise ArtifactError(
            ARTIFACT_TOO_MANY,
            f"artifact argument carries more than {resolved.max_items} files",
        )
    payloads = [read_artifact_argument(item, resolved) for item in items]
    if resolved.max_total_bytes is not None:
        total = sum(len(payload.content) for payload in payloads)
        if total > resolved.max_total_bytes:
            raise ArtifactError(
                ARTIFACT_TOTAL_TOO_LARGE,
                "artifact argument exceeds the declared max_total_bytes",
            )
    return payloads


def artifact_descriptors(values: Any) -> list[dict[str, Any]]:
    """The frozen form of a list-valued artifact input: every descriptor without content."""

    return [artifact_descriptor(value) for value in _artifact_sequence(values)]


def verify_artifact_output(value: Any, spec: ArtifactSpec | Mapping[str, Any]) -> ArtifactFile:
    """Verify one returned file object against the output spec; return its content-free facts."""

    if not isinstance(value, Mapping):
        raise ArtifactError(ARTIFACT_MALFORMED, "artifact output must be an object")
    raw = {key: item for key, item in value.items() if key != _CONTENT_FIELD}
    try:
        facts = ArtifactFile.model_validate(raw)
    except ValidationError as exc:
        raise ArtifactError(ARTIFACT_MALFORMED, "artifact output is malformed") from exc
    _verified_content(value, facts, _spec(spec))
    return facts


def artifact_output(name: str, media_type: str, content: bytes) -> dict[str, Any]:
    """Build a correctly hashed and sized output object for one returned file."""

    if not isinstance(content, bytes):
        raise TypeError("artifact output content must be bytes")
    facts = ArtifactFile(
        name=name,
        media_type=str(media_type or "").strip().lower(),
        byte_size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )
    return {**facts.model_dump(), _CONTENT_FIELD: base64.b64encode(content).decode("ascii")}
