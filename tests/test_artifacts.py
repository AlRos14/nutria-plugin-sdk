from __future__ import annotations

import base64
import hashlib

import pytest
from pydantic import ValidationError

from nutria_plugin import (
    validate_declared_outputs,
    ARTIFACT_MALFORMED,
    ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED,
    ARTIFACT_MISSING_CONTENT,
    ARTIFACT_SHA256_MISMATCH,
    ARTIFACT_SIZE_MISMATCH,
    ARTIFACT_TOO_LARGE,
    ARTIFACT_TOO_MANY,
    ARTIFACT_TOTAL_TOO_LARGE,
    MAX_ARTIFACT_BYTES,
    ArtifactError,
    ArtifactDescriptor,
    ArtifactSpec,
    ArtifactPayload,
    CapabilityInputBinding,
    CapabilityOutputBinding,
    artifact_descriptor,
    artifact_descriptors,
    artifact_output,
    media_type_accepted,
    read_artifact_argument,
    read_artifact_arguments,
    validate_capability_result,
)
from tests.test_manifest import _minimal_manifest

PDF_HEADER = b"%PDF-1.7"
PNG_HEADER = b"\x89PNG\r\n\x1a\n"


def _spec(**overrides: object) -> ArtifactSpec:
    return ArtifactSpec(
        media_types=["application/pdf"],
        max_bytes=64,
        delivery="inline_base64",
        **overrides,
    )


def _wire_artifact(
    content: bytes = PDF_HEADER,
    *,
    media_type: str = "application/pdf",
    artifact_ref: str = "world:artifact:label-123",
    name: str = "shipping-label.pdf",
) -> dict[str, object]:
    return {
        "artifact_ref": artifact_ref,
        "sha256": hashlib.sha256(content).hexdigest(),
        "media_type": media_type,
        "byte_size": len(content),
        "name": name,
        "content_base64": base64.b64encode(content).decode("ascii"),
    }


def _input_binding(**overrides: object) -> dict[str, object]:
    return {
        "kind": "resource",
        "semantic_field": "attachment",
        "argument_name": "attachment",
        "resource_type": "artifact",
        "required": True,
        "data_class": "non_personal",
        "accepted_origins": ["world_resource"],
        "artifact": {
            "media_types": ["application/pdf"],
            "max_bytes": 64,
            "delivery": "inline_base64",
        },
        **overrides,
    }


def test_artifact_input_spec_accepts_exact_and_major_wildcard_types() -> None:
    exact = _spec()
    wildcard = ArtifactSpec(
        media_types=["image/*"], max_bytes=MAX_ARTIFACT_BYTES, delivery="inline_base64"
    )

    assert exact.media_types == ["application/pdf"]
    assert wildcard.media_types == ["image/*"]


@pytest.mark.parametrize(
    "payload",
    [
        {"media_types": [], "max_bytes": 10, "delivery": "inline_base64"},
        {"media_types": ["image/png; charset=utf-8"], "max_bytes": 10, "delivery": "inline_base64"},
        {"media_types": ["*/pdf"], "max_bytes": 10, "delivery": "inline_base64"},
        {"media_types": ["image/*+xml"], "max_bytes": 10, "delivery": "inline_base64"},
        {"media_types": ["application/pdf"], "max_bytes": 0, "delivery": "inline_base64"},
        {
            "media_types": ["application/pdf"],
            "max_bytes": MAX_ARTIFACT_BYTES + 1,
            "delivery": "inline_base64",
        },
        {"media_types": ["application/pdf"], "max_bytes": 10, "delivery": "file_path"},
    ],
)
def test_artifact_input_spec_rejects_invalid_media_size_or_delivery(payload: dict) -> None:
    with pytest.raises(ValidationError):
        ArtifactSpec.model_validate(payload)


def test_artifact_input_without_spec_stays_a_plain_reference() -> None:
    # Shape of the Host's own ``terminal`` contract: artifact references, no bytes delivered.
    binding = CapabilityInputBinding.model_validate(
        {
            "kind": "resource",
            "semantic_field": "resource_refs",
            "data_class": "operational_identifier",
            "argument_name": "input_refs",
            "resource_type": "artifact",
            "required": False,
            "accepted_origins": ["world_resource"],
        }
    )
    assert binding.artifact is None


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "value", "resource_type": None},
        {"resource_type": "document"},
    ],
)
def test_artifact_input_spec_is_rejected_for_other_input_types(changes: dict) -> None:
    with pytest.raises(ValidationError, match="allowed only"):
        CapabilityInputBinding.model_validate(_input_binding(**changes))


def test_many_is_accepted_only_on_artifact_spec_inputs() -> None:
    binding = CapabilityInputBinding.model_validate(_input_binding(many=True))

    assert binding.many is True
    assert binding.artifact is not None
    assert CapabilityInputBinding.model_validate(_input_binding()).many is False


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "value", "resource_type": None, "artifact": None},
        {"resource_type": "document", "artifact": None},
        {"artifact": None},
    ],
)
def test_many_is_rejected_on_inputs_that_are_not_artifact_specs(changes: dict) -> None:
    with pytest.raises(ValidationError, match="many is allowed only"):
        CapabilityInputBinding.model_validate(_input_binding(many=True, **changes))


def test_artifact_spec_many_limits_default_and_bounds() -> None:
    assert _spec().max_items == 10
    assert _spec().max_total_bytes is None
    assert ArtifactSpec(
        media_types=["application/pdf"],
        max_bytes=MAX_ARTIFACT_BYTES,
        delivery="inline_base64",
        max_items=20,
        max_total_bytes=MAX_ARTIFACT_BYTES * 20,
    ).max_items == 20
    for invalid in (0, 21):
        with pytest.raises(ValidationError):
            _spec(max_items=invalid)
    with pytest.raises(ValidationError, match="max_total_bytes"):
        _spec(max_items=2, max_total_bytes=MAX_ARTIFACT_BYTES * 2 + 1)
    with pytest.raises(ValidationError):
        _spec(max_total_bytes=0)


def test_artifact_output_spec_is_optional_and_artifact_only() -> None:
    reference = CapabilityOutputBinding.model_validate(
        {
            "result_path": ".artifacts",
            "resource_type": "artifact",
            "output_name": "artifacts",
            "many": True,
            "data_class": "operational_identifier",
        }
    )
    assert reference.artifact is None
    # A reference output is not decoded: plain refs (as the Host's terminal returns) stay valid.
    validate_declared_outputs(
        {"artifacts": [{"ref": "artifact:1"}]},
        [reference.model_dump(mode="json")],
    )

    spec = {"media_types": ["application/pdf"], "max_bytes": 10, "delivery": "inline_base64"}
    with pytest.raises(ValidationError, match="allowed only on outputs of type artifact"):
        CapabilityOutputBinding.model_validate(
            {
                "result_path": ".file",
                "resource_type": "document",
                "output_name": "file",
                "data_class": "non_personal",
                "artifact": spec,
            }
        )
    for invalid in (0, MAX_ARTIFACT_BYTES + 1):
        with pytest.raises(ValidationError):
            CapabilityOutputBinding.model_validate(
                {
                    "result_path": ".file",
                    "resource_type": "artifact",
                    "output_name": "file",
                    "data_class": "non_personal",
                    "artifact": {**spec, "max_bytes": invalid},
                }
            )



def test_read_artifact_argument_accepts_pdf_and_png_headers() -> None:
    pdf = read_artifact_argument(_wire_artifact(), _spec())
    png = read_artifact_argument(
        _wire_artifact(PNG_HEADER, media_type="image/png"),
        ArtifactSpec(
            media_types=["image/*"], max_bytes=64, delivery="inline_base64"
        ),
    )

    assert isinstance(pdf, ArtifactPayload)
    assert pdf.content == PDF_HEADER
    assert pdf.sha256 == hashlib.sha256(PDF_HEADER).hexdigest()
    assert png.content == PNG_HEADER


@pytest.mark.parametrize(
    ("change", "spec", "expected_code"),
    [
        (
            lambda value: value.pop("content_base64"),
            _spec(),
            ARTIFACT_MISSING_CONTENT,
        ),
        (
            lambda value: value.update(sha256="0" * 64),
            _spec(),
            ARTIFACT_SHA256_MISMATCH,
        ),
        (
            lambda value: value.update(byte_size=len(PDF_HEADER) + 1),
            _spec(),
            ARTIFACT_SIZE_MISMATCH,
        ),
        (
            lambda value: None,
            ArtifactSpec(
                media_types=["application/pdf"], max_bytes=4, delivery="inline_base64"
            ),
            ARTIFACT_TOO_LARGE,
        ),
        (
            lambda value: value.update(media_type="image/png"),
            _spec(),
            ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED,
        ),
        (
            lambda value: value.update(content_base64="%%invalid%%"),
            _spec(),
            ARTIFACT_MALFORMED,
        ),
    ],
)
def test_read_artifact_argument_reports_each_stable_error_code(
    change, spec: ArtifactSpec, expected_code: str
) -> None:
    value = _wire_artifact()
    change(value)

    with pytest.raises(ArtifactError) as raised:
        read_artifact_argument(value, spec)

    assert raised.value.code == expected_code


def test_read_artifact_argument_rejects_malformed_descriptor() -> None:
    value = _wire_artifact()
    value["extra"] = "not part of the artifact contract"

    with pytest.raises(ArtifactError) as raised:
        read_artifact_argument(value, _spec())

    assert raised.value.code == ARTIFACT_MALFORMED


def test_read_artifact_arguments_verifies_each_file_in_order() -> None:
    values = [
        _wire_artifact(artifact_ref="world:artifact:label-1", name="one.pdf"),
        _wire_artifact(
            PNG_HEADER,
            media_type="image/png",
            artifact_ref="world:artifact:label-2",
            name="two.png",
        ),
    ]
    spec = ArtifactSpec(
        media_types=["application/pdf", "image/*"],
        max_bytes=64,
        delivery="inline_base64",
        max_items=2,
        max_total_bytes=16,
    )

    payloads = read_artifact_arguments(values, spec)

    assert [item.name for item in payloads] == ["one.pdf", "two.png"]
    assert [item.content for item in payloads] == [PDF_HEADER, PNG_HEADER]
    assert all(isinstance(item, ArtifactPayload) for item in payloads)
    assert read_artifact_arguments([], spec) == []


@pytest.mark.parametrize(
    ("values", "spec", "expected_code"),
    [
        (
            [_wire_artifact()] * 3,
            _spec(max_items=2),
            ARTIFACT_TOO_MANY,
        ),
        (
            [
                _wire_artifact(artifact_ref="world:artifact:one"),
                _wire_artifact(artifact_ref="world:artifact:two"),
            ],
            _spec(max_total_bytes=10),
            ARTIFACT_TOTAL_TOO_LARGE,
        ),
        (
            [
                {
                    "artifact_ref": "world:artifact:missing-content",
                    "sha256": "0" * 64,
                    "media_type": "application/pdf",
                    "byte_size": 1,
                    "name": "x.pdf",
                }
            ],
            _spec(),
            ARTIFACT_MISSING_CONTENT,
        ),
        (
            [_wire_artifact(), "not-an-object"],
            _spec(),
            ARTIFACT_MALFORMED,
        ),
    ],
)
def test_read_artifact_arguments_reports_each_stable_error_code(
    values: list, spec: ArtifactSpec, expected_code: str
) -> None:
    with pytest.raises(ArtifactError) as raised:
        read_artifact_arguments(values, spec)

    assert raised.value.code == expected_code


@pytest.mark.parametrize("values", [{"artifact_ref": "one"}, "not-a-list", 7])
def test_read_artifact_arguments_requires_a_list(values) -> None:
    with pytest.raises(ArtifactError) as raised:
        read_artifact_arguments(values, _spec())

    assert raised.value.code == ARTIFACT_MALFORMED


def test_artifact_descriptors_strips_content_from_every_element() -> None:
    values = [
        _wire_artifact(artifact_ref="world:artifact:one", name="one.pdf"),
        _wire_artifact(artifact_ref="world:artifact:two", name="two.pdf"),
    ]

    descriptors = artifact_descriptors(values)

    assert [item["artifact_ref"] for item in descriptors] == [
        "world:artifact:one",
        "world:artifact:two",
    ]
    assert all("content_base64" not in item for item in descriptors)
    assert descriptors == [artifact_descriptor(value) for value in values]
    with pytest.raises(ArtifactError) as raised:
        artifact_descriptors({"artifact_ref": "not-a-list"})
    assert raised.value.code == ARTIFACT_MALFORMED


def test_artifact_descriptor_strips_wire_content_and_payload_bytes() -> None:
    wire = _wire_artifact()
    descriptor = artifact_descriptor(wire)
    payload = read_artifact_argument(wire, _spec())

    assert "content_base64" not in descriptor
    assert "content" not in artifact_descriptor(payload)
    assert descriptor == ArtifactDescriptor.model_validate(descriptor).model_dump()


def test_media_type_accepted_matches_exact_and_major_wildcards() -> None:
    assert media_type_accepted("application/pdf", ["application/pdf"])
    assert media_type_accepted("image/png", ["image/*"])
    assert not media_type_accepted("text/plain", ["image/*"])
    assert not media_type_accepted("image/png; charset=utf-8", ["image/*"])


def test_artifact_output_helper_round_trips_through_capability_validation() -> None:
    for name, media_type, content in (
        ("label.pdf", "application/pdf", PDF_HEADER),
        ("preview.png", "image/png", PNG_HEADER),
    ):
        output = artifact_output(name, media_type, content)
        payload = {"file": output}
        capability = {
            "produces": [
                {
                    "result_path": ".file",
                    "resource_type": "artifact",
                    "max_bytes": 64,
                }
            ]
        }

        assert validate_capability_result(capability, structured_content=payload) == payload


def test_manifest_without_0_9_artifact_fields_remains_valid() -> None:
    # This is the same schema-6.0 manifest shape accepted by SDK 0.8.0.
    from nutria_plugin import PluginManifest

    assert PluginManifest.model_validate(_minimal_manifest()).schema_version == "6.0"
