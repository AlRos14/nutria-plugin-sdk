"""Capability-family contracts as declarative data.

A family is the shared contract of one capability-domain root: the verbs a fixed consumer can call
without knowing the provider, the fields it reads or sends, the effect class, the expected facts and
the conformance vectors every implementer runs. The mechanism here is generic: it validates
``CapabilityDescriptor.implements`` against packaged JSON data and knows nothing about any business
domain.

Family data lives in ``families/<root>.json`` inside this package and is loaded with
:func:`importlib.resources`, so it works from a source checkout and from the wheel.
"""

from __future__ import annotations

import re
from functools import lru_cache
from importlib.resources import files
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from .artifacts import media_type_accepted
from .capabilities import (
    CapabilityDescriptor,
    CapabilityEffect,
    CompletionBasis,
    DataClass,
    ResourceType,
)
from .domains import BUSINESS_DOMAIN_ROOTS
from .operation_facts import OperationFacts

_FIELD_NAME = r"^[a-z][a-z0-9_]{0,63}$"
_VERB_ID = r"^[a-z][a-z0-9_]{0,40}(?:\.[a-z][a-z0-9_]{0,40}){2}$"
_MEDIA_TYPE = re.compile(r"^[a-z0-9!#$&^_.+-]+/(?:[a-z0-9!#$&^_.+-]+|\*)$")

#: Stable violation codes returned by :func:`check_family_conformance`. Each code may carry a
#: ``:<detail>`` suffix identifying the verb, field or media type at fault.
FAMILY_INVALID_REFERENCE = "invalid_family_reference"
FAMILY_UNKNOWN_ROOT = "unknown_family_root"
FAMILY_DATA_INVALID = "family_data_invalid"
FAMILY_UNKNOWN_MAJOR = "unknown_family_major"
FAMILY_UNKNOWN_VERB = "unknown_family_verb"
FAMILY_DOMAIN_OUTSIDE_ROOT = "family_domain_outside_root"
FAMILY_EFFECT_MISMATCH = "family_effect_mismatch"
FAMILY_MISSING_INPUT = "missing_family_input"
FAMILY_MISSING_OUTPUT = "missing_family_output"
FAMILY_INCOMPATIBLE_INPUT_DATA_CLASS = "incompatible_family_input_data_class"
FAMILY_INCOMPATIBLE_OUTPUT_DATA_CLASS = "incompatible_family_output_data_class"
FAMILY_OUTPUT_NOT_ARTIFACT = "family_output_not_artifact"
FAMILY_OUTPUT_ARTIFACT_SPEC_MISSING = "family_output_artifact_spec_missing"
FAMILY_OUTPUT_MEDIA_TYPE = "family_output_media_type_not_accepted"
FAMILY_COMPLETION_BASIS_MISMATCH = "family_completion_basis_mismatch"


class FamilyLookupError(ValueError):
    """A family, major or verb that the packaged data does not contain."""

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class FamilyField(BaseModel):
    """One field a family consumer reads or sends, with its fixed meaning and unit."""

    name: str = Field(..., pattern=_FIELD_NAME)
    data_class: DataClass
    unit: str = Field(..., min_length=1, max_length=200)
    meaning: str = Field(..., min_length=1, max_length=2_000)
    #: Closed vocabulary for enumerated fields such as a normalized status.
    values: list[str] = Field(default_factory=list)
    #: Required media types when this field is a file artifact (for example ``application/pdf``).
    artifact_media_types: list[str] = Field(default_factory=list)

    model_config = {"extra": "forbid"}

    @field_validator("values")
    @classmethod
    def _validate_values(cls, value: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))
        if any(not re.fullmatch(_FIELD_NAME, item) for item in cleaned):
            raise ValueError("family field values must be stable lowercase tokens")
        return cleaned

    @field_validator("artifact_media_types")
    @classmethod
    def _validate_media_types(cls, value: list[str]) -> list[str]:
        normalized = [str(item).strip().lower() for item in value]
        if any(not _MEDIA_TYPE.fullmatch(item) for item in normalized):
            raise ValueError("family field media types must be exact MIME types or major wildcards")
        if len(normalized) != len(set(normalized)):
            raise ValueError("family field media types must not contain duplicates")
        return normalized


class FamilyFieldSource(BaseModel):
    """Provenance: the file a family field was taken from.

    Sources are data, never copied into a manifest, and are not consulted by the validator.
    """

    field: str = Field(..., pattern=_FIELD_NAME)
    file: str = Field(..., min_length=1, max_length=300)

    model_config = {"extra": "forbid"}


class FamilyRequiredFacts(BaseModel):
    """Operation facts a successful execution of an effect verb must report.

    ``facts`` uses the existing :class:`nutria_plugin.operation_facts.OperationFacts` field names;
    ``receipt_kinds`` is the family-level receipt vocabulary, independent of provider receipt names.
    """

    facts: list[str] = Field(default_factory=list)
    receipt_kinds: list[str] = Field(default_factory=list)

    model_config = {"extra": "forbid"}

    @field_validator("facts")
    @classmethod
    def _validate_facts(cls, value: list[str]) -> list[str]:
        known = frozenset(OperationFacts.model_fields)
        cleaned = list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))
        unknown = sorted(set(cleaned) - known)
        if unknown:
            raise ValueError(
                "family required facts must use OperationFacts field names; unknown: "
                + ", ".join(unknown)
            )
        return cleaned

    @field_validator("receipt_kinds")
    @classmethod
    def _validate_receipts(cls, value: list[str]) -> list[str]:
        cleaned = list(dict.fromkeys(str(item).strip() for item in value if str(item).strip()))
        if any(not re.fullmatch(r"^[a-z][a-z0-9_.-]{0,127}$", item) for item in cleaned):
            raise ValueError("family receipt kinds must be stable lowercase identifiers")
        return cleaned


class FamilyConformanceVector(BaseModel):
    """One shared case every implementer of a verb runs against its own provider fixtures."""

    id: str = Field(..., pattern=_FIELD_NAME)
    description: str = Field(..., min_length=1, max_length=2_000)
    given: dict[str, Any] = Field(default_factory=dict)
    expected: dict[str, Any] = Field(..., min_length=1)

    model_config = {"extra": "forbid"}


class FamilyVerb(BaseModel):
    """One verb of a family."""

    id: str = Field(..., pattern=_VERB_ID)
    description: str = Field(..., min_length=1, max_length=2_000)
    effect: CapabilityEffect
    #: Optional verbs are implemented only by carriers that really have them (for example a portal
    #: confirmation step); the family does not require every implementer to offer them.
    optional: bool = False
    completion_basis: CompletionBasis | None = None
    required_facts: FamilyRequiredFacts = Field(default_factory=FamilyRequiredFacts)
    inputs: list[FamilyField] = Field(default_factory=list)
    outputs: list[FamilyField] = Field(..., min_length=1)
    sources: list[FamilyFieldSource] = Field(..., min_length=1)
    conformance_vectors: list[FamilyConformanceVector] = Field(..., min_length=1)

    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def _validate_verb(self) -> "FamilyVerb":
        input_names = [item.name for item in self.inputs]
        output_names = [item.name for item in self.outputs]
        if len(input_names) != len(set(input_names)):
            raise ValueError("family verb inputs must not repeat a field")
        if len(output_names) != len(set(output_names)):
            raise ValueError("family verb outputs must not repeat a field")
        if self.effect == CapabilityEffect.READ:
            if self.completion_basis is not None:
                raise ValueError("read family verbs do not declare a completion basis")
            if self.required_facts.facts or self.required_facts.receipt_kinds:
                raise ValueError("read family verbs do not require operation facts")
        else:
            if self.completion_basis is None:
                raise ValueError("effect family verbs require a completion basis")
            if not (self.required_facts.facts or self.required_facts.receipt_kinds):
                raise ValueError("effect family verbs require at least one operation fact")
        field_names = set(input_names) | set(output_names)
        source_fields = {item.field for item in self.sources}
        unknown_sources = sorted(source_fields - field_names)
        if unknown_sources:
            raise ValueError(
                "family sources must name an input or output field: "
                + ", ".join(unknown_sources)
            )
        missing_sources = sorted(field_names - source_fields)
        if missing_sources:
            raise ValueError(
                "family fields require a source file: " + ", ".join(missing_sources)
            )
        vector_ids = [item.id for item in self.conformance_vectors]
        if len(vector_ids) != len(set(vector_ids)):
            raise ValueError("family conformance vectors must not repeat an id")
        output_fields = {field.name: field for field in self.outputs}
        for vector in self.conformance_vectors:
            unknown = sorted(
                key for key in vector.expected if key.split(".", 1)[0] not in output_fields
            )
            if unknown:
                raise ValueError(
                    f"conformance vector {vector.id!r} expects unknown output fields: "
                    + ", ".join(unknown)
                )
            for key, value in vector.expected.items():
                field = output_fields[key.split(".", 1)[0]]
                if isinstance(value, str) and field.values and value not in field.values:
                    raise ValueError(
                        f"conformance vector {vector.id!r} expects a value outside "
                        f"{field.name!r}: {value!r}"
                    )
        return self


class FamilyDefinition(BaseModel):
    """One packaged family file: ``families/<family>.json``."""

    family: str = Field(..., pattern=r"^[a-z][a-z0-9_]{0,40}$")
    major: int = Field(..., ge=1)
    description: str = Field(..., min_length=1, max_length=2_000)
    verbs: list[FamilyVerb] = Field(..., min_length=1)

    model_config = {"extra": "forbid"}

    @model_validator(mode="after")
    def _validate_family(self) -> "FamilyDefinition":
        if self.family not in BUSINESS_DOMAIN_ROOTS:
            raise ValueError("a family id must be a known capability-domain root")
        verb_ids = [verb.id for verb in self.verbs]
        if len(verb_ids) != len(set(verb_ids)):
            raise ValueError("family verbs must not repeat an id")
        prefix = f"{self.family}."
        misplaced = [verb_id for verb_id in verb_ids if not verb_id.startswith(prefix)]
        if misplaced:
            raise ValueError(
                "family verbs must start with their family root: " + ", ".join(misplaced)
            )
        return self


@lru_cache(maxsize=1)
def family_roots() -> frozenset[str]:
    """Roots that ship family data in this SDK."""

    directory = files("nutria_plugin").joinpath("families")
    try:
        names = {entry.name for entry in directory.iterdir() if entry.name.endswith(".json")}
    except (FileNotFoundError, NotADirectoryError, OSError):
        return frozenset()
    return frozenset(name[: -len(".json")] for name in names)


def _family_path(root: str) -> Any:
    return files("nutria_plugin").joinpath("families", f"{root}.json")


@lru_cache(maxsize=None)
def load_family(root: str, major: int) -> FamilyDefinition:
    """Load one packaged family at an exact major.

    Raises :class:`FamilyLookupError` when the root, the major or the data itself is not available.
    """

    name = str(root).strip()
    if name not in BUSINESS_DOMAIN_ROOTS or name not in family_roots():
        raise FamilyLookupError(
            f"unknown capability family: {name!r}", code=FAMILY_UNKNOWN_ROOT
        )
    if not isinstance(major, int) or isinstance(major, bool) or major < 1:
        raise FamilyLookupError(
            f"family {name!r} major must be a positive integer", code=FAMILY_UNKNOWN_MAJOR
        )
    try:
        raw = _family_path(name).read_text(encoding="utf-8")
    except (FileNotFoundError, OSError) as exc:
        raise FamilyLookupError(
            f"unknown capability family: {name!r}", code=FAMILY_UNKNOWN_ROOT
        ) from exc
    try:
        definition = FamilyDefinition.model_validate_json(raw)
    except ValidationError as exc:
        raise FamilyLookupError(
            f"family data for {name!r} is invalid: {exc}", code=FAMILY_DATA_INVALID
        ) from exc
    if definition.family != name:
        raise FamilyLookupError(
            f"family data for {name!r} declares family {definition.family!r}",
            code=FAMILY_DATA_INVALID,
        )
    if definition.major != major:
        raise FamilyLookupError(
            f"family {name!r} is published at major {definition.major}, not {major}",
            code=FAMILY_UNKNOWN_MAJOR,
        )
    return definition


def _split_verb_ref(verb_ref: str) -> tuple[str, int]:
    verb_id, separator, major_text = str(verb_ref).strip().rpartition("@")
    if not separator or not re.fullmatch(
        r"^[a-z][a-z0-9_]{0,40}(?:\.[a-z][a-z0-9_]{0,40}){2}$", verb_id
    ):
        raise FamilyLookupError(
            f"invalid family verb reference: {verb_ref!r}", code=FAMILY_INVALID_REFERENCE
        )
    if not major_text.isdigit() or int(major_text) < 1:
        raise FamilyLookupError(
            f"invalid family major in reference: {verb_ref!r}", code=FAMILY_INVALID_REFERENCE
        )
    return verb_id, int(major_text)


def family_verb(verb_ref: str) -> FamilyVerb:
    """Return the family verb named by ``<verb id>@<major>``."""

    verb_id, major = _split_verb_ref(verb_ref)
    root = verb_id.split(".", 1)[0]
    definition = load_family(root, major)
    for verb in definition.verbs:
        if verb.id == verb_id:
            return verb
    raise FamilyLookupError(
        f"family {definition.family!r}@{major} has no verb {verb_id!r}",
        code=FAMILY_UNKNOWN_VERB,
    )


def _implementation_domains(capability: CapabilityDescriptor) -> set[str]:
    from .domains import domain_root

    found: set[str] = set()
    for domain in capability.domains:
        try:
            found.add(domain_root(domain))
        except ValueError:
            continue
    return found


def _check_verb(
    capability: CapabilityDescriptor,
    verb_ref: str,
    definition: FamilyDefinition,
    verb: FamilyVerb,
) -> list[str]:
    violations: list[str] = []
    if definition.family not in _implementation_domains(capability):
        violations.append(f"{FAMILY_DOMAIN_OUTSIDE_ROOT}:{verb_ref}")
    if capability.effect != verb.effect:
        violations.append(f"{FAMILY_EFFECT_MISMATCH}:{verb_ref}")
    inputs = {item.semantic_field: item for item in capability.inputs}
    for field in verb.inputs:
        binding = inputs.get(field.name)
        if binding is None:
            violations.append(f"{FAMILY_MISSING_INPUT}:{field.name}")
        elif binding.data_class != field.data_class:
            violations.append(f"{FAMILY_INCOMPATIBLE_INPUT_DATA_CLASS}:{field.name}")
    outputs = {item.output_name: item for item in capability.produces}
    for field in verb.outputs:
        binding = outputs.get(field.name)
        if binding is None:
            violations.append(f"{FAMILY_MISSING_OUTPUT}:{field.name}")
            continue
        if binding.data_class != field.data_class:
            violations.append(f"{FAMILY_INCOMPATIBLE_OUTPUT_DATA_CLASS}:{field.name}")
        if not field.artifact_media_types:
            continue
        resource_type = (
            binding.resource_type.value
            if isinstance(binding.resource_type, ResourceType)
            else str(binding.resource_type)
        )
        if resource_type != "artifact":
            violations.append(f"{FAMILY_OUTPUT_NOT_ARTIFACT}:{field.name}")
        elif binding.artifact is None:
            violations.append(f"{FAMILY_OUTPUT_ARTIFACT_SPEC_MISSING}:{field.name}")
        else:
            not_accepted = [
                media_type
                for media_type in field.artifact_media_types
                if not media_type_accepted(media_type, binding.artifact.media_types)
            ]
            for media_type in not_accepted:
                violations.append(
                    f"{FAMILY_OUTPUT_MEDIA_TYPE}:{field.name}:{media_type}"
                )
    if verb.completion_basis is not None:
        actual = capability.completion.basis if capability.completion is not None else None
        if actual != verb.completion_basis:
            violations.append(f"{FAMILY_COMPLETION_BASIS_MISMATCH}:{verb_ref}")
    return violations


def check_family_conformance(capability: CapabilityDescriptor) -> list[str]:
    """Return stable violation codes for every family verb a capability declares.

    An empty list means every ``implements`` entry is backed by the packaged family data, the
    capability's domain tree contains the family root, its effect matches, its declared inputs and
    outputs cover the required fields with compatible data classes, and an effect's completion basis
    matches. A capability without ``implements`` has nothing to check and returns ``[]``.
    """

    violations: list[str] = []
    for verb_ref in capability.implements:
        try:
            verb_id, major = _split_verb_ref(verb_ref)
        except FamilyLookupError as exc:
            violations.append(f"{exc.code}:{verb_ref}")
            continue
        root = verb_id.split(".", 1)[0]
        try:
            definition = load_family(root, major)
        except FamilyLookupError as exc:
            code = exc.code or FAMILY_UNKNOWN_ROOT
            detail = verb_ref if code == FAMILY_UNKNOWN_MAJOR else root
            violations.append(f"{code}:{detail}")
            continue
        verb = next((item for item in definition.verbs if item.id == verb_id), None)
        if verb is None:
            violations.append(f"{FAMILY_UNKNOWN_VERB}:{verb_id}")
            continue
        violations.extend(_check_verb(capability, verb_ref, definition, verb))
    return list(dict.fromkeys(violations))


__all__ = [
    "FAMILY_COMPLETION_BASIS_MISMATCH",
    "FAMILY_DATA_INVALID",
    "FAMILY_DOMAIN_OUTSIDE_ROOT",
    "FAMILY_EFFECT_MISMATCH",
    "FAMILY_INCOMPATIBLE_INPUT_DATA_CLASS",
    "FAMILY_INCOMPATIBLE_OUTPUT_DATA_CLASS",
    "FAMILY_INVALID_REFERENCE",
    "FAMILY_MISSING_INPUT",
    "FAMILY_MISSING_OUTPUT",
    "FAMILY_OUTPUT_ARTIFACT_SPEC_MISSING",
    "FAMILY_OUTPUT_MEDIA_TYPE",
    "FAMILY_OUTPUT_NOT_ARTIFACT",
    "FAMILY_UNKNOWN_MAJOR",
    "FAMILY_UNKNOWN_ROOT",
    "FAMILY_UNKNOWN_VERB",
    "FamilyConformanceVector",
    "FamilyDefinition",
    "FamilyField",
    "FamilyFieldSource",
    "FamilyLookupError",
    "FamilyRequiredFacts",
    "FamilyVerb",
    "check_family_conformance",
    "family_roots",
    "family_verb",
    "load_family",
]
