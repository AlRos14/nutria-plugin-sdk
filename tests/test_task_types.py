"""Optional ``manifest.task_types``: plugins suggest power tiers by task type."""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

import nutria_plugin
from nutria_plugin import (
    PluginManifest,
    TaskTypeCoverage,
    TaskTypeDescriptor,
)
from nutria_plugin.cli import main
from nutria_plugin.signing import (
    SignatureStatus,
    _canonical_payload,
    generate_keypair,
    sign_manifest,
    verify_manifest,
)

FIXTURES = Path(__file__).parent / "fixtures"

PIECE_CAPABILITY = "brand_studio.image.place_product"
KIT_CAPABILITY = "brand_studio.brand_kit.compose"

PIECE_TASK_TYPE = {
    "id": "brand_studio.piece_with_product",
    "label": {"es": "Pieza con producto", "en": "Product piece"},
    "description": "Composition, creative direction, packaging check.",
    "recommended_power": "maxima",
    "covers": {"capabilities": [PIECE_CAPABILITY]},
}

KIT_TASK_TYPE = {
    "id": "brand_studio.brand_kit",
    "label": {"es": "Kit de marca"},
    "description": "Build a brand kit from the source documents.",
    "recommended_power": "alta",
    "covers": {"capabilities": [KIT_CAPABILITY]},
}


def _capability(capability_id: str, tool: str) -> dict:
    return {
        "id": capability_id,
        "title": "Produce brand work",
        "description": "Produce one brand studio output.",
        "domains": ["content"],
        "effect": "read",
        "effect_scope": "world",
        "tool": tool,
        "connection_id": "brand_studio",
        "requirements": {
            "authority": "read",
            "audience": ["private_internal", "team_internal"],
        },
        "exposure": "model",
        "produces": [
            {
                "result_path": ".output",
                "resource_type": "brand_studio.output",
                "output_name": "output",
                "data_class": "non_personal",
            }
        ],
    }


def _manifest(**overrides) -> dict:
    payload = {
        "schema_version": "6.0",
        "id": "brand-studio",
        "name": "Brand Studio",
        "version": "0.1.0",
        "description": "Creates brand and design pieces.",
        "author": "Nutria",
        "runtime_types": ["remote_mcp"],
        "capabilities": [
            _capability(PIECE_CAPABILITY, "place_product"),
            _capability(KIT_CAPABILITY, "compose_brand_kit"),
        ],
        "world_providers": [
            {
                "id": "brand_studio",
                "title": "Brand Studio",
                "description": "Authoritative brand studio outputs.",
                "connection_id": "brand_studio",
                "resource_types": [
                    {
                        "id": "brand_studio.output",
                        "title": "Output",
                        "description": "One brand studio output.",
                        "identity_fields": ["id"],
                    }
                ],
            }
        ],
    }
    payload.update(overrides)
    return payload


def test_type_is_exported() -> None:
    assert "TaskTypeDescriptor" in nutria_plugin.__all__
    assert "TaskTypeCoverage" in nutria_plugin.__all__
    assert "RecommendedPower" in nutria_plugin.__all__
    assert TaskTypeDescriptor.model_config["extra"] == "forbid"
    assert TaskTypeCoverage.model_config["extra"] == "forbid"


def test_default_is_none_not_stated() -> None:
    manifest = PluginManifest.model_validate(_manifest())
    assert manifest.task_types is None
    assert manifest.model_dump(mode="json")["task_types"] is None
    assert "task_types" not in manifest.model_dump(mode="json", exclude_none=True)


@pytest.mark.parametrize(
    "fixture,raw_sha256,dump_sha256,file_sha256",
    [
        (
            "manifest_0_9_mrw.json",
            "c5a70ede713cc935563257b6a23da256982057faa090507588d6a1fa92b17e55",
            "e6ee1d5069de19049e1c38a64b6f1f80beb6a2e450f3acde395145ba31ef57f3",
            "7d39651df3565089e0e3bb15f91ea739ea9661232cc521fd610aeb72f905877d",
        ),
        (
            "manifest_0_10_email.json",
            "dc478ac24769e10ea27d9bfc22f1884f6cf16f18ef1030f2279c93ed8c1dcf42",
            "0808d81fe2220bae32aa2bdc5506253cca0103aa87f439caf693a80a24fd8b3c",
            "c9c14acadd642619008ddc44a3f64906f271273e94ef936b0728158030a6fb9c",
        ),
        (
            "manifest_0_13_wordpress_server.json",
            "43c13f3d245718dfc154964059f3cd927e427f27eb839b6a10ff9f49f4d891d3",
            "1461f0037f708709126dbe02a462c58838b74426806aac87c1fff46378c7e61a",
            "3c3ff4ab4645d4da640a6b8b748462e6f8ca3de80711539d7d89473da784dc63",
        ),
    ],
)
def test_older_manifests_keep_byte_identical_canonical_payload_and_dump(
    fixture: str, raw_sha256: str, dump_sha256: str, file_sha256: str, tmp_path: Path
) -> None:
    # Baseline hashes captured from SDK 0.14.0 before `task_types` existed.
    raw = json.loads((FIXTURES / fixture).read_text(encoding="utf-8"))
    manifest = PluginManifest.model_validate(raw)
    assert manifest.task_types is None

    assert hashlib.sha256(_canonical_payload(raw)).hexdigest() == raw_sha256

    dumped = manifest.model_dump(mode="json", exclude_none=True)
    assert "task_types" not in dumped
    assert hashlib.sha256(_canonical_payload(dumped)).hexdigest() == dump_sha256

    target = tmp_path / "plugin.json"
    manifest.to_file(target)
    assert target.read_bytes() == (json.dumps(dumped, indent=2) + "\n").encode("utf-8")
    assert hashlib.sha256(target.read_bytes()).hexdigest() == file_sha256


def test_existing_signed_manifest_without_task_types_verifies(monkeypatch) -> None:
    raw = json.loads((FIXTURES / "manifest_0_10_email.json").read_text(encoding="utf-8"))
    manifest = PluginManifest.model_validate(raw)
    payload = manifest.model_dump(mode="json", exclude_none=True)
    assert "task_types" not in payload

    private_key, public_key = generate_keypair()
    payload["signature"] = sign_manifest(payload, private_key)
    monkeypatch.setenv("NUTRIA_PLUGIN_TRUSTED_KEYS", json.dumps([public_key]))
    assert verify_manifest(payload) == SignatureStatus.VERIFIED


def test_valid_declaration_with_two_task_types() -> None:
    manifest = PluginManifest.model_validate(_manifest(task_types=[PIECE_TASK_TYPE, KIT_TASK_TYPE]))
    assert [task_type.id for task_type in manifest.task_types] == [
        "brand_studio.piece_with_product",
        "brand_studio.brand_kit",
    ]
    piece = manifest.task_types[0]
    assert piece.label == {"es": "Pieza con producto", "en": "Product piece"}
    assert piece.description == "Composition, creative direction, packaging check."
    assert piece.recommended_power == "maxima"
    assert piece.covers.capabilities == [PIECE_CAPABILITY]
    assert manifest.task_types[1].recommended_power == "alta"


@pytest.mark.parametrize("power", ["habitual", "alta", "maxima"])
def test_recommended_power_values_accepted(power: str) -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["recommended_power"] = power
    manifest = PluginManifest.model_validate(_manifest(task_types=[task_type]))
    assert manifest.task_types[0].recommended_power == power


def test_duplicate_task_type_id_rejected() -> None:
    duplicate = copy.deepcopy(KIT_TASK_TYPE)
    duplicate["id"] = PIECE_TASK_TYPE["id"]
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(task_types=[PIECE_TASK_TYPE, duplicate]))
    message = str(excinfo.value)
    assert "brand_studio.piece_with_product" in message
    assert "duplicate" in message.lower()


def test_wrong_prefix_rejected() -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["id"] = "other_studio.piece_with_product"
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(task_types=[task_type]))
    message = str(excinfo.value)
    assert "other_studio.piece_with_product" in message
    assert "brand_studio" in message
    assert "prefix" in message


def test_hyphenated_plugin_id_uses_underscore_prefix() -> None:
    manifest = PluginManifest.model_validate(_manifest(task_types=[PIECE_TASK_TYPE]))
    assert manifest.id == "brand-studio"
    assert manifest.task_types[0].id == "brand_studio.piece_with_product"

    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["id"] = "brand-studio.piece_with_product"
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(task_types=[task_type]))


def test_unknown_or_foreign_capability_rejected() -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = {"capabilities": ["other_studio.piece.compose"]}
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(task_types=[task_type]))
    message = str(excinfo.value)
    assert "other_studio.piece.compose" in message
    assert "brand_studio.piece_with_product" in message


def test_capability_covered_twice_rejected() -> None:
    second = copy.deepcopy(KIT_TASK_TYPE)
    second["covers"] = {"capabilities": [PIECE_CAPABILITY]}
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(task_types=[PIECE_TASK_TYPE, second]))
    message = str(excinfo.value)
    assert PIECE_CAPABILITY in message
    assert "more than one" in message
    assert PIECE_TASK_TYPE["id"] in message
    assert KIT_TASK_TYPE["id"] in message


def test_duplicate_capability_within_one_task_type_rejected() -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = {"capabilities": [PIECE_CAPABILITY, PIECE_CAPABILITY]}
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(task_types=[task_type]))
    assert PIECE_CAPABILITY in str(excinfo.value)


def test_empty_task_types_rejected() -> None:
    with pytest.raises(ValidationError, match="task_types must not be empty"):
        PluginManifest.model_validate(_manifest(task_types=[]))


def test_explicit_null_task_types_is_not_stated() -> None:
    manifest = PluginManifest.model_validate(_manifest(task_types=None))
    assert manifest.task_types is None
    assert "task_types" not in manifest.model_dump(mode="json", exclude_none=True)


def test_bad_recommended_power_rejected() -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["recommended_power"] = "ultra"
    with pytest.raises(ValidationError, match="recommended_power"):
        PluginManifest.model_validate(_manifest(task_types=[task_type]))


def test_label_requires_es_or_en() -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["label"] = {"fr": "Pièce avec produit"}
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(task_types=[task_type]))
    message = str(excinfo.value)
    assert "label" in message
    assert "es" in message and "en" in message


def test_label_must_not_be_empty_and_values_are_bounded() -> None:
    for label in ({}, {"es": ""}, {"es": "x" * 81}, {"en": "x" * 80, "fr": ""}):
        task_type = copy.deepcopy(PIECE_TASK_TYPE)
        task_type["label"] = label
        with pytest.raises(ValidationError):
            PluginManifest.model_validate(_manifest(task_types=[task_type]))

    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["label"] = {"en": "x" * 80}
    manifest = PluginManifest.model_validate(_manifest(task_types=[task_type]))
    assert manifest.task_types[0].label == {"en": "x" * 80}


@pytest.mark.parametrize(
    "field,value",
    [
        ("description", ""),
        ("description", "x" * 501),
        ("id", "brand_studio.Piece"),
        ("id", "brand_studio"),
        ("id", "brand_studio." + "x" * 65),
    ],
)
def test_descriptor_field_bounds_and_id_shape(field: str, value: str) -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type[field] = value
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(task_types=[task_type]))


@pytest.mark.parametrize(
    "covers",
    [
        {},
        {"capabilities": []},
        {"skills": []},
        {"capabilities": [], "skills": []},
    ],
)
def test_coverage_requires_at_least_one_capability_or_skill(covers: dict) -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = covers
    with pytest.raises(ValidationError, match="at least one capability or skill"):
        PluginManifest.model_validate(_manifest(task_types=[task_type]))


def test_skills_only_domain_valid() -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = {"skills": ["piece-guide", "product-guide"]}
    manifest = PluginManifest.model_validate(_manifest(task_types=[task_type]))
    assert manifest.task_types[0].covers.capabilities == []
    assert manifest.task_types[0].covers.skills == ["piece-guide", "product-guide"]


def test_capabilities_and_skills_together_valid() -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = {
        "capabilities": [PIECE_CAPABILITY],
        "skills": ["piece-guide"],
    }
    manifest = PluginManifest.model_validate(_manifest(task_types=[task_type]))
    assert manifest.task_types[0].covers.capabilities == [PIECE_CAPABILITY]
    assert manifest.task_types[0].covers.skills == ["piece-guide"]


@pytest.mark.parametrize(
    "skill",
    [
        "",
        "Brand",
        "brand_guide",
        "brand.guide",
        "-brand",
        "brand guide",
        "a" * 65,
    ],
)
def test_skill_name_shape_rejected(skill: str) -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = {"skills": [skill]}
    with pytest.raises(ValidationError):
        PluginManifest.model_validate(_manifest(task_types=[task_type]))


@pytest.mark.parametrize("skill", ["a", "a" * 64, "brand-guide-2"])
def test_valid_skill_names_accepted(skill: str) -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = {"skills": [skill]}
    manifest = PluginManifest.model_validate(_manifest(task_types=[task_type]))
    assert manifest.task_types[0].covers.skills == [skill]


def test_duplicate_skill_within_one_task_type_rejected() -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = {"skills": ["piece-guide", "piece-guide"]}
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(task_types=[task_type]))
    assert "piece-guide" in str(excinfo.value)


def test_skill_covered_twice_rejected() -> None:
    first = copy.deepcopy(PIECE_TASK_TYPE)
    first["covers"] = {"skills": ["shared-guide"]}
    second = copy.deepcopy(KIT_TASK_TYPE)
    second["covers"] = {"skills": ["shared-guide"]}
    with pytest.raises(ValidationError) as excinfo:
        PluginManifest.model_validate(_manifest(task_types=[first, second]))
    message = str(excinfo.value)
    assert "shared-guide" in message
    assert "more than one" in message
    assert PIECE_TASK_TYPE["id"] in message
    assert KIT_TASK_TYPE["id"] in message


def test_absent_skills_omit_skill_key_in_serialization() -> None:
    manifest = PluginManifest.model_validate(_manifest(task_types=[PIECE_TASK_TYPE, KIT_TASK_TYPE]))
    plain = manifest.model_dump(mode="json")
    assert all(task_type["covers"]["skills"] == [] for task_type in plain["task_types"])
    for kwargs in ({"exclude_none": True}, {"exclude_defaults": True}):
        dumped = manifest.model_dump(mode="json", **kwargs)
        assert all("skills" not in task_type["covers"] for task_type in dumped["task_types"])
    assert "routines" not in manifest.model_dump(mode="json", exclude_none=True)
    assert "routines" not in manifest.model_dump(mode="json", exclude_defaults=True)


def test_0_15_shaped_manifest_round_trips_byte_identical(tmp_path: Path, monkeypatch) -> None:
    raw = _manifest(task_types=[PIECE_TASK_TYPE, KIT_TASK_TYPE])
    manifest = PluginManifest.model_validate(raw)
    payload = manifest.model_dump(mode="json", exclude_none=True)
    assert "routines" not in payload
    assert all(set(item["covers"]) == {"capabilities"} for item in payload["task_types"])

    target = tmp_path / "plugin.json"
    manifest.to_file(target)
    original_bytes = target.read_bytes()
    assert original_bytes == (json.dumps(payload, indent=2) + "\n").encode("utf-8")

    loaded = PluginManifest.from_file(target)
    assert loaded == manifest
    assert loaded.model_dump(mode="json", exclude_none=True) == payload
    second = tmp_path / "plugin-copy.json"
    loaded.to_file(second)
    assert second.read_bytes() == original_bytes

    private_key, public_key = generate_keypair()
    signed = copy.deepcopy(payload)
    signed["signature"] = sign_manifest(signed, private_key)
    monkeypatch.setenv("NUTRIA_PLUGIN_TRUSTED_KEYS", json.dumps([public_key]))
    assert verify_manifest(signed) == SignatureStatus.VERIFIED
    revalidated = PluginManifest.model_validate(signed)
    reserialized = revalidated.model_dump(mode="json", exclude_none=True)
    reserialized["signature"] = revalidated.signature
    assert reserialized == signed


def _write_plugin_with_skills(tmp_path: Path, covers: dict, skills: dict[str, str]) -> Path:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = covers
    plugin_dir = tmp_path / "plugin"
    plugin_dir.mkdir()
    (plugin_dir / "plugin.json").write_text(
        json.dumps(_manifest(task_types=[task_type])), encoding="utf-8"
    )
    for name, content in skills.items():
        skill_dir = plugin_dir / "skills" / name
        skill_dir.mkdir(parents=True)
        (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")
    return plugin_dir


@pytest.mark.parametrize("command", ["validate", "pack"])
def test_cli_rejects_unknown_covered_skill(
    tmp_path: Path, monkeypatch, capsys, command: str
) -> None:
    monkeypatch.chdir(tmp_path)
    plugin_dir = _write_plugin_with_skills(tmp_path, {"skills": ["missing-guide"]}, {})
    args = ["validate", str(plugin_dir)]
    if command == "pack":
        args = ["pack", str(plugin_dir), "-o", str(tmp_path / "out.zip")]
    assert main(args) == 1
    output = capsys.readouterr()
    assert "task type brand_studio.piece_with_product covers unknown skill missing-guide" in (
        output.out + output.err
    )
    assert not (tmp_path / "out.zip").exists()


def test_cli_accepts_existing_covered_skill(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    plugin_dir = _write_plugin_with_skills(
        tmp_path,
        {"skills": ["piece-guide"]},
        {"piece-guide": ("---\nname: piece-guide\ndescription: Guidance.\n---\nBody\n")},
    )
    assert main(["validate", str(plugin_dir)]) == 0
    assert main(["pack", str(plugin_dir), "-o", str(tmp_path / "out.zip")]) == 0
    assert (tmp_path / "out.zip").is_file()


def test_cli_rejects_covered_skill_with_mismatched_frontmatter_name(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    plugin_dir = _write_plugin_with_skills(
        tmp_path,
        {"skills": ["piece-guide"]},
        {"piece-guide": ("---\nname: other-guide\ndescription: Guidance.\n---\nBody\n")},
    )
    assert main(["validate", str(plugin_dir)]) == 1
    assert main(["pack", str(plugin_dir), "-o", str(tmp_path / "out.zip")]) == 1


def test_unknown_keys_rejected_on_task_type_and_coverage() -> None:
    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["tier"] = "maxima"
    with pytest.raises(ValidationError, match="tier"):
        PluginManifest.model_validate(_manifest(task_types=[task_type]))

    task_type = copy.deepcopy(PIECE_TASK_TYPE)
    task_type["covers"] = {"capabilities": [PIECE_CAPABILITY], "extra": True}
    with pytest.raises(ValidationError, match="extra"):
        PluginManifest.model_validate(_manifest(task_types=[task_type]))


def test_round_trip_and_signing(tmp_path: Path, monkeypatch) -> None:
    manifest = PluginManifest.model_validate(_manifest(task_types=[PIECE_TASK_TYPE, KIT_TASK_TYPE]))

    plain = manifest.model_dump(mode="json")
    assert [item["id"] for item in plain["task_types"]] == [
        "brand_studio.piece_with_product",
        "brand_studio.brand_kit",
    ]
    restored = PluginManifest.from_json_bytes(json.dumps(plain).encode("utf-8"))
    assert restored == manifest

    excluded = manifest.model_dump(mode="json", exclude_none=True)
    assert len(excluded["task_types"]) == 2
    restored_excluded = PluginManifest.from_json_bytes(json.dumps(excluded).encode("utf-8"))
    assert restored_excluded == manifest

    target = tmp_path / "plugin.json"
    manifest.to_file(target)
    assert PluginManifest.from_file(target) == manifest

    private_key, public_key = generate_keypair()
    signed = copy.deepcopy(excluded)
    signed["signature"] = sign_manifest(signed, private_key)
    monkeypatch.setenv("NUTRIA_PLUGIN_TRUSTED_KEYS", json.dumps([public_key]))
    assert verify_manifest(signed) == SignatureStatus.VERIFIED
    revalidated = PluginManifest.model_validate(signed)
    assert revalidated.signature == signed["signature"]
    assert revalidated.model_dump(exclude={"signature"}) == manifest.model_dump(
        exclude={"signature"}
    )
