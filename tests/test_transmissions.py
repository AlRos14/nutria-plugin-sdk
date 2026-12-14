"""Transmission contract declarations on capability descriptors."""

from __future__ import annotations

import copy
import json
import zipfile

import pytest
from pydantic import ValidationError

import nutria_plugin
from nutria_plugin import (
    MAX_TRANSMISSION_FIELDS_PER_ROUTE,
    MAX_TRANSMISSION_ROUTES,
    TRANSMISSION_CONFORMANCE_VECTORS,
    CapabilityDescriptor,
    PluginManifest,
    TransmissionContract,
    TransmissionField,
    TransmissionRoute,
    pack_plugin,
)
from nutria_plugin.transmissions import TransmissionContract as DirectTransmissionContract

_OMIT = object()


def _field(**overrides):
    payload = {"name": "note_id", "source": "argument"}
    payload.update(overrides)
    return payload


def _route(**overrides):
    payload = {
        "id": "notes.read",
        "receiver": "notes.service",
        "protocol": "https",
        "phases": ["read"],
        "fields": [_field()],
    }
    payload.update(overrides)
    return payload


def _mediated(**route_overrides):
    return {"mode": "mediated", "routes": [_route(**route_overrides)]}


def _read_capability(transmission=_OMIT, **overrides):
    payload = {
        "id": "example.notes.read",
        "title": "Read one note",
        "description": "Read one note by its identifier.",
        "domains": ["external"],
        "effect": "read",
        "effect_scope": "world",
        "tool": "get_note",
        "requirements": {
            "authority": "read",
            "audience": ["private_internal", "team_internal"],
        },
        "exposure": "model",
        "inputs": [
            {
                "kind": "value",
                "semantic_field": "note_id",
                "argument_name": "note_id",
                "data_class": "operational_identifier",
                "accepted_origins": ["current_user", "world_resource"],
            }
        ],
        "produces": [
            {
                "result_path": ".note",
                "resource_type": "example.note",
                "output_name": "note",
                "data_class": "non_personal",
            }
        ],
    }
    if transmission is not _OMIT:
        payload["transmission"] = transmission
    payload.update(overrides)
    return payload


def _write_capability(transmission=_OMIT, **overrides):
    payload = _read_capability(
        id="example.notes.write",
        title="Write one note",
        description="Write one note in plugin-local state.",
        effect="write",
        effect_scope="internal_state",
        tool="write_note",
        requirements={
            "authority": "write_internal",
            "audience": ["private_internal", "team_internal"],
        },
        completion={"evidence": "none"},
    )
    if transmission is not _OMIT:
        payload["transmission"] = transmission
    payload.update(overrides)
    return payload


def _prepared_capability(transmission=_OMIT, **overrides):
    payload = _write_capability(
        effect="external_write",
        effect_scope="world",
        requirements={
            "authority": "write_external",
            "audience": ["private_internal", "team_internal"],
        },
        prepared_action={
            "preview_argument": "preview_only",
            "preview_value": True,
            "execute_value": False,
            "ttl_seconds": 900,
        },
        idempotency={
            "argument_name": "idempotency_key",
            "required_for_execution": True,
        },
        completion={
            "evidence": "declared",
            "receipts": ["example.note.created"],
            "basis": "confirmed_mutation",
            "targets": "single",
        },
    )
    if transmission is not _OMIT:
        payload["transmission"] = transmission
    payload.update(overrides)
    return payload


def _reviewable_capability(transmission=_OMIT, **overrides):
    payload = _prepared_capability(
        exposure="host",
        reviewable_action_id="example-delivery",
        non_callable_reason={
            "code": "prepared_execution_only",
            "safe_summary": "Execution is restricted to the prepared-action host.",
        },
    )
    payload.pop("prepared_action")
    if transmission is not _OMIT:
        payload["transmission"] = transmission
    payload.update(overrides)
    return payload


def _manifest_payload(transmission=_OMIT):
    capability = _read_capability(transmission, connection_id="example")
    return {
        "schema_version": "6.0",
        "id": "example-notes",
        "name": "Example Notes",
        "version": "0.1.0",
        "description": "Reads notes through a declared example service.",
        "author": "Example",
        "runtime_types": ["remote_mcp"],
        "capabilities": [capability],
        "world_providers": [
            {
                "id": "example",
                "title": "Example",
                "description": "Authoritative example notes.",
                "connection_id": "example",
                "resource_types": [
                    {
                        "id": "example.note",
                        "title": "Note",
                        "description": "One example note.",
                        "identity_fields": ["id"],
                        "inspect_capability": "example.notes.read",
                    }
                ],
            }
        ],
    }


def test_transmission_symbols_are_exported_from_the_package():
    assert nutria_plugin.TransmissionContract is DirectTransmissionContract
    for name in (
        "TransmissionContract",
        "TransmissionRoute",
        "TransmissionField",
        "TransmissionMode",
        "TransmissionProtocol",
        "TransmissionPhase",
        "TransmissionSource",
        "TRANSMISSION_CONFORMANCE_VECTORS",
        "MAX_TRANSMISSION_ROUTES",
        "MAX_TRANSMISSION_FIELDS_PER_ROUTE",
        "MAX_TRANSMISSION_PHASES_PER_ROUTE",
    ):
        assert name in nutria_plugin.__all__
        assert hasattr(nutria_plugin, name)


def test_contract_defaults_and_local_mode_without_routes():
    contract = TransmissionContract.model_validate({"mode": "local"})
    assert contract.mode == "local"
    assert contract.routes == []

    explicit = TransmissionContract.model_validate({"mode": "local", "routes": []})
    assert explicit == contract


def test_route_and_field_defaults():
    route = TransmissionRoute.model_validate(_route())
    field = route.fields[0]
    assert route.max_calls == 1
    assert field.required is True
    assert field.binding is None


def test_mediated_route_round_trips_through_json_dump():
    transmission = _mediated(max_calls=3, fields=[_field(binding="EXAMPLE_SETTING")])
    descriptor = CapabilityDescriptor.model_validate(_read_capability(transmission))
    dumped = descriptor.model_dump(mode="json", exclude_none=True)
    assert dumped["transmission"]["routes"][0]["max_calls"] == 3
    assert dumped["transmission"]["routes"][0]["fields"][0]["binding"] == "EXAMPLE_SETTING"
    assert CapabilityDescriptor.model_validate(dumped) == descriptor


def test_empty_fields_list_is_explicit_and_preserved():
    route = TransmissionRoute.model_validate(_route(fields=[]))
    assert route.fields == []
    dumped = route.model_dump(mode="json", exclude_none=True)
    assert dumped["fields"] == []


def test_route_fields_key_is_required_even_when_empty():
    payload = _route()
    payload.pop("fields")
    with pytest.raises(ValidationError, match="fields"):
        TransmissionRoute.model_validate(payload)


@pytest.mark.parametrize("protocol", ["https", "mcp", "smtp", "imap", "ssh", "cli", "public_web"])
def test_every_protocol_is_accepted(protocol):
    assert TransmissionRoute.model_validate(_route(protocol=protocol)).protocol == protocol


@pytest.mark.parametrize(
    "source",
    [
        "argument",
        "resource",
        "artifact",
        "state",
        "setting",
        "credential",
        "constant",
        "derived",
        "response",
    ],
)
def test_every_field_source_is_accepted(source):
    field = TransmissionField.model_validate(_field(source=source))
    assert field.source == source


@pytest.mark.parametrize("slug", ["a", "a" * 96, "notes.read-service_v2", "route-1"])
@pytest.mark.parametrize("key", ["id", "receiver"])
def test_route_slugs_accept_stable_lowercase_forms(slug, key):
    route = TransmissionRoute.model_validate(_route(**{key: slug}))
    assert getattr(route, key) == slug


@pytest.mark.parametrize(
    "slug",
    [
        "",
        "Notes.read",
        "1notes.read",
        "-notes.read",
        ".notes.read",
        "_notes.read",
        "notes read",
        "notes/read",
        "notes:read",
        "notes@read",
        "https://example.test",
        "nötes.read",
        "a" * 97,
    ],
)
@pytest.mark.parametrize("key", ["id", "receiver"])
def test_route_slugs_reject_urls_and_unsafe_forms(slug, key):
    with pytest.raises(ValidationError, match=key):
        TransmissionRoute.model_validate(_route(**{key: slug}))


@pytest.mark.parametrize(
    "name", ["note_id", "note.id", "note-id", "_note", "NoteId", "NOTE_ID", "a" * 128]
)
def test_field_names_accept_safe_ascii_identifiers(name):
    assert TransmissionField.model_validate(_field(name=name)).name == name


@pytest.mark.parametrize(
    "name",
    [
        "",
        "1note",
        ".note",
        "-note",
        "note id",
        "note/id",
        "note$id",
        "note:name",
        "note@id",
        "nöte",
        "a" * 129,
    ],
)
def test_field_names_reject_unsafe_identifiers(name):
    with pytest.raises(ValidationError, match="name"):
        TransmissionField.model_validate(_field(name=name))


@pytest.mark.parametrize(
    "binding", ["EXAMPLE_API_KEY", "example_setting", "Example.Setting-1", "_PRIVATE"]
)
def test_field_binding_accepts_uppercase_env_key_forms(binding):
    field = TransmissionField.model_validate(_field(binding=binding))
    assert field.binding == binding


@pytest.mark.parametrize(
    "binding", ["", "1EXAMPLE", "EXAMPLE KEY", "EXAMPLE/KEY", "https://example.test", "a" * 129]
)
def test_field_binding_rejects_unsafe_forms(binding):
    with pytest.raises(ValidationError, match="binding"):
        TransmissionField.model_validate(_field(binding=binding))


def test_field_binding_is_optional_and_defaults_to_none():
    assert TransmissionField.model_validate(_field()).binding is None
    assert TransmissionField.model_validate(_field(binding=None)).binding is None


@pytest.mark.parametrize("key", ["name", "source"])
def test_field_required_keys_cannot_be_omitted(key):
    payload = _field()
    payload.pop(key)
    with pytest.raises(ValidationError, match=key):
        TransmissionField.model_validate(payload)


@pytest.mark.parametrize("key", ["id", "receiver", "protocol", "phases", "fields"])
def test_route_required_keys_cannot_be_omitted(key):
    payload = _route()
    payload.pop(key)
    with pytest.raises(ValidationError, match=key):
        TransmissionRoute.model_validate(payload)


def test_mode_is_required():
    with pytest.raises(ValidationError, match="mode"):
        TransmissionContract.model_validate({})


@pytest.mark.parametrize("mode", ["remote", "LOCAL", "", "public_web"])
def test_unknown_modes_are_rejected(mode):
    with pytest.raises(ValidationError, match="mode"):
        TransmissionContract.model_validate({"mode": mode})


@pytest.mark.parametrize("protocol", ["http", "ftp", "websocket", "HTTPS", ""])
def test_unknown_protocols_are_rejected(protocol):
    with pytest.raises(ValidationError, match="protocol"):
        TransmissionRoute.model_validate(_route(protocol=protocol))


@pytest.mark.parametrize("phase", ["delete", "READ", "", "commit"])
def test_unknown_phases_are_rejected(phase):
    with pytest.raises(ValidationError, match="phases"):
        TransmissionRoute.model_validate(_route(phases=[phase]))


@pytest.mark.parametrize("source", ["prompt", "model", "output", ""])
def test_unknown_field_sources_are_rejected(source):
    with pytest.raises(ValidationError, match="source"):
        TransmissionField.model_validate(_field(source=source))


def test_mediated_requires_at_least_one_route():
    for payload in ({"mode": "mediated"}, {"mode": "mediated", "routes": []}):
        with pytest.raises(ValidationError, match="requires at least one route"):
            TransmissionContract.model_validate(payload)


def test_local_rejects_routes():
    with pytest.raises(ValidationError, match="local transmission must not declare routes"):
        TransmissionContract.model_validate({**_mediated(), "mode": "local"})


def test_duplicate_route_ids_are_rejected():
    payload = {"mode": "mediated", "routes": [_route(), _route(receiver="other.service")]}
    with pytest.raises(ValidationError, match="must not repeat a route id"):
        TransmissionContract.model_validate(payload)


def test_duplicate_phases_are_rejected():
    with pytest.raises(ValidationError, match="must not contain duplicates"):
        TransmissionRoute.model_validate(_route(phases=["read", "read"]))


def test_empty_phases_are_rejected():
    with pytest.raises(ValidationError, match="phases"):
        TransmissionRoute.model_validate(_route(phases=[]))


def test_duplicate_field_names_are_rejected_even_across_sources():
    fields = [_field(), _field(source="resource", binding="EXAMPLE_ID")]
    with pytest.raises(ValidationError, match="must not repeat a field name"):
        TransmissionRoute.model_validate(_route(fields=fields))


def test_route_list_is_bounded():
    routes = [_route(id=f"route-{index}") for index in range(MAX_TRANSMISSION_ROUTES + 1)]
    with pytest.raises(ValidationError, match="routes"):
        TransmissionContract.model_validate({"mode": "mediated", "routes": routes})


def test_field_list_is_bounded():
    fields = [
        _field(name=f"field_{index}") for index in range(MAX_TRANSMISSION_FIELDS_PER_ROUTE + 1)
    ]
    with pytest.raises(ValidationError, match="fields"):
        TransmissionRoute.model_validate(_route(fields=fields))


@pytest.mark.parametrize("max_calls", [1, 2, 128])
def test_max_calls_accepts_the_declared_range(max_calls):
    route = TransmissionRoute.model_validate(_route(max_calls=max_calls))
    assert route.max_calls == max_calls


@pytest.mark.parametrize("max_calls", [0, 129, -1, True, False, 1.0, 2.5, "2", None])
def test_max_calls_is_a_strict_bounded_int(max_calls):
    with pytest.raises(ValidationError, match="max_calls"):
        TransmissionRoute.model_validate(_route(max_calls=max_calls))


@pytest.mark.parametrize("required", [1, 0, "true", "false", None, 1.0])
def test_field_required_is_a_strict_bool(required):
    with pytest.raises(ValidationError, match="required"):
        TransmissionField.model_validate(_field(required=required))


@pytest.mark.parametrize("required", [True, False])
def test_field_required_accepts_bools(required):
    assert TransmissionField.model_validate(_field(required=required)).required is required


def test_unknown_contract_key_is_rejected():
    with pytest.raises(ValidationError, match="endpoint_url"):
        TransmissionContract.model_validate({"mode": "local", "endpoint_url": "https://x.test"})


def test_unknown_route_key_is_rejected():
    with pytest.raises(ValidationError, match="url"):
        TransmissionRoute.model_validate(_route(url="https://example.test"))


def test_field_values_and_untyped_unknowns_are_rejected():
    with pytest.raises(ValidationError, match="value"):
        TransmissionField.model_validate(_field(value="secret-value"))
    with pytest.raises(ValidationError, match="metadata"):
        TransmissionField.model_validate(_field(metadata={"anything": 1}))


def test_routes_must_be_a_list_of_routes():
    with pytest.raises(ValidationError, match="routes"):
        TransmissionContract.model_validate({"mode": "mediated", "routes": _route()})


def test_legacy_capability_without_transmission_is_unknown_not_local():
    descriptor = CapabilityDescriptor.model_validate(_read_capability())
    assert descriptor.transmission is None
    dumped = descriptor.model_dump(mode="json", exclude_none=True)
    assert "transmission" not in dumped
    # A plain dump states the None explicitly; exclusion is the package form.
    assert descriptor.model_dump(mode="json")["transmission"] is None


def test_explicit_null_transmission_is_treated_as_not_stated():
    descriptor = CapabilityDescriptor.model_validate(_read_capability(None))
    assert descriptor.transmission is None
    assert "transmission" not in descriptor.model_dump(mode="json", exclude_none=True)


def test_capability_rejects_a_non_object_transmission():
    with pytest.raises(ValidationError, match="transmission"):
        CapabilityDescriptor.model_validate(_read_capability("mediated"))


@pytest.mark.parametrize("phases", [["read"], ["maintenance"], ["read", "maintenance"]])
def test_read_capability_accepts_read_and_maintenance_phases(phases):
    descriptor = CapabilityDescriptor.model_validate(_read_capability(_mediated(phases=phases)))
    assert descriptor.transmission.routes[0].phases == phases


@pytest.mark.parametrize(
    "phases", [["preview"], ["execute"], ["read", "preview"], ["read", "execute"]]
)
def test_read_capability_rejects_preview_and_execute_phases(phases):
    with pytest.raises(ValidationError, match="preview or execute phases"):
        CapabilityDescriptor.model_validate(_read_capability(_mediated(phases=phases)))


@pytest.mark.parametrize("phases", [["execute"], ["maintenance"], ["execute", "maintenance"]])
def test_write_capability_accepts_execute_and_maintenance_phases(phases):
    descriptor = CapabilityDescriptor.model_validate(_write_capability(_mediated(phases=phases)))
    assert descriptor.transmission.routes[0].phases == phases


@pytest.mark.parametrize("phases", [["read"], ["read", "execute"], ["maintenance", "read"]])
def test_write_capability_rejects_read_phase(phases):
    with pytest.raises(ValidationError, match="transmission read phase"):
        CapabilityDescriptor.model_validate(_write_capability(_mediated(phases=phases)))


def test_external_write_capability_also_rejects_read_phase():
    with pytest.raises(ValidationError, match="transmission read phase"):
        CapabilityDescriptor.model_validate(_prepared_capability(_mediated(phases=["read"])))


def test_preview_phase_requires_prepared_action_or_reviewable_action_id():
    with pytest.raises(
        ValidationError,
        match="preview phase requires a prepared_action or reviewable_action_id",
    ):
        CapabilityDescriptor.model_validate(_write_capability(_mediated(phases=["preview"])))


@pytest.mark.parametrize("phases", [["preview"], ["preview", "execute"]])
def test_preview_phase_accepts_a_prepared_action(phases):
    descriptor = CapabilityDescriptor.model_validate(_prepared_capability(_mediated(phases=phases)))
    assert descriptor.transmission.routes[0].phases == phases


@pytest.mark.parametrize("phases", [["preview"], ["preview", "execute"]])
def test_preview_phase_accepts_a_reviewable_action_id(phases):
    descriptor = CapabilityDescriptor.model_validate(
        _reviewable_capability(_mediated(phases=phases))
    )
    assert descriptor.transmission.routes[0].phases == phases


def test_transmission_fields_are_not_checked_against_capability_inputs():
    transmission = _mediated(
        fields=[
            _field(name="not_an_input", source="argument"),
            _field(name="download", source="artifact"),
            _field(name="token_name", source="credential", binding="EXAMPLE_API_KEY"),
        ]
    )
    descriptor = CapabilityDescriptor.model_validate(_read_capability(transmission, inputs=[]))
    names = [field.name for field in descriptor.transmission.routes[0].fields]
    assert names == ["not_an_input", "download", "token_name"]


def test_local_transmission_on_a_capability_has_no_routes():
    descriptor = CapabilityDescriptor.model_validate(_read_capability({"mode": "local"}))
    assert descriptor.transmission.mode == "local"
    assert descriptor.transmission.routes == []


@pytest.mark.parametrize(
    "vector", TRANSMISSION_CONFORMANCE_VECTORS, ids=lambda vector: vector["name"]
)
def test_transmission_conformance_vectors(vector):
    payload = copy.deepcopy(vector["capability"])
    if vector["valid"]:
        descriptor = CapabilityDescriptor.model_validate(payload)
        if "transmission" in payload:
            assert descriptor.transmission is not None
        else:
            assert descriptor.transmission is None
    else:
        with pytest.raises(ValidationError) as excinfo:
            CapabilityDescriptor.model_validate(payload)
        assert vector["error_contains"] in str(excinfo.value)


def test_transmission_conformance_vector_names_are_unique():
    names = [vector["name"] for vector in TRANSMISSION_CONFORMANCE_VECTORS]
    assert len(names) == len(set(names))
    assert "legacy_capability_without_transmission" in names


def test_legacy_manifest_serializes_without_transmission(tmp_path):
    manifest = PluginManifest.model_validate(_manifest_payload())
    assert manifest.capabilities[0].transmission is None

    dumped = manifest.model_dump(mode="json", exclude_none=True)
    assert "transmission" not in json.dumps(dumped)

    target = tmp_path / "plugin.json"
    manifest.to_file(target)
    text = target.read_text(encoding="utf-8")
    assert "transmission" not in text
    assert PluginManifest.from_file(target).capabilities[0].transmission is None


def test_legacy_manifest_packaging_preserves_the_original_plugin_json(tmp_path):
    plugin_dir = tmp_path / "plugin"
    plugin_dir.mkdir()
    original = json.dumps(_manifest_payload(), indent=2) + "\n"
    (plugin_dir / "plugin.json").write_text(original, encoding="utf-8")

    archive = pack_plugin(plugin_dir, tmp_path / "plugin.zip")

    with zipfile.ZipFile(archive) as bundle:
        packed = bundle.read("plugin.json").decode("utf-8")
    assert packed == original
    assert "transmission" not in packed


def test_manifest_with_transmission_validates_and_round_trips(tmp_path):
    manifest = PluginManifest.model_validate(_manifest_payload(_mediated()))
    transmission = manifest.capabilities[0].transmission
    assert transmission.mode == "mediated"
    assert transmission.routes[0].receiver == "notes.service"

    target = tmp_path / "plugin.json"
    manifest.to_file(target)
    assert "transmission" in target.read_text(encoding="utf-8")
    assert PluginManifest.from_file(target) == manifest


def test_manifest_rejects_a_read_capability_with_a_preview_route():
    payload = _manifest_payload(_mediated(phases=["preview"]))
    with pytest.raises(ValidationError, match="preview or execute phases"):
        PluginManifest.model_validate(payload)


def test_credential_must_be_declared_by_package():
    payload = _manifest_payload(
        _mediated(fields=[_field(name="token", source="credential", binding="NOTE_TOKEN")])
    )
    with pytest.raises(ValidationError, match="declared secret"):
        PluginManifest.model_validate(payload)
    payload["required_secrets"] = ["NOTE_TOKEN"]
    PluginManifest.model_validate(payload)
