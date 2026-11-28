# Python API reference

SDK 0.8.0 exposes the strict schema 6.0 API.

```python
from nutria_plugin import (
    __version__,
    PluginManifest, PluginPaths, PluginScope, PluginRuntimeType,
    CapabilityDescriptor, CapabilityEffect, CapabilityExposure,
    CapabilityRequirement, CapabilityInputBinding, CapabilityOutputBinding,
    ResourceBinding, ResourceType, ResourceTypeDescriptor,
    WorldProjectionDescriptor, WorldProviderDescriptor,
    PreparedActionDescriptor, IdempotencyDescriptor, CompletionDescriptor,
    NonCallableReason, AUDIENCE_VOCABULARY, PRIVATE_OUTPUT_CLASSES,
    ReviewableActionContract, ReviewableActionField, ReviewableActionMode,
    PluginAdminExtension, PluginAdminExtensionKind,
    PluginAdminExtensionPlacement,
    PluginAdminFlow, PluginAdminFlowKind, PluginAdminFlowPlacement,
    PluginBundleError, load_plugin_bundle, extract_plugin_bundle, validate_zip,
    PackagingError, scaffold_plugin, pack_plugin, validate_plugin_dir,
    SignatureStatus, generate_keypair, sign_manifest, verify_manifest,
    PluginReceipt, ReceiptBindingError, HOST_CONTROL_RECEIPT_FIELDS,
    RECEIPT_CONFORMANCE_VECTORS, required_receipt_fields,
    check_receipt_bindings, assert_receipt_bindings,
    assert_server_receipt_bindings, host_controlled_tools,
    assert_host_preserves_receipt,
)
```

`PluginCompatibility` and `model_callable` are not part of this API.
Callability is represented by `CapabilityExposure`; host/admin exposure also
requires `NonCallableReason`.

## Manifest

```python
from pathlib import Path
from nutria_plugin import PluginManifest

manifest = PluginManifest.from_file(Path("plugin.json"))
same = PluginManifest.from_json_bytes(Path("plugin.json").read_bytes())
manifest.to_file(Path("plugin.json"))
payload = manifest.model_dump(mode="json", exclude_none=True)
```

Validation is strict: schema version must be `6.0`, top-level extras are
rejected, and capability/provider/action references are checked together.

## Bundles and packaging

```python
from pathlib import Path
from nutria_plugin import (
    load_plugin_bundle, extract_plugin_bundle, validate_zip,
    scaffold_plugin, validate_plugin_dir, pack_plugin,
)

raw = Path("plugin.zip").read_bytes()
manifest = load_plugin_bundle(raw)
errors = validate_zip(raw)
extract_plugin_bundle(raw, Path("installed/plugin"))

scaffold_plugin(Path("my-plugin"), "my-plugin", "My Plugin")
errors = validate_plugin_dir(Path("my-plugin"))
archive = pack_plugin(Path("my-plugin"), Path("dist/my-plugin.zip"))
```

`validate_zip(raw)` returns a list of validation errors; an empty list means the
ZIP passed the structural checks. `validate_plugin_dir(...)` also returns a
list of errors. Unsafe bundles raise `PluginBundleError`; pack operations that
cannot produce a valid bundle raise `PackagingError`.

## Signing

```python
from nutria_plugin import generate_keypair, sign_manifest, verify_manifest

private_pem, public_pem = generate_keypair()
payload = manifest.model_dump(mode="json", exclude_none=True)
payload["signature"] = sign_manifest(payload, private_pem)
status = verify_manifest(payload)
```

Signing uses ECDSA P-256 over canonical JSON with the `signature` field removed.

## Conversation scope

```python
from nutria_plugin import apply_conversation_scope, scoped_argument

arguments = apply_conversation_scope(capability, {"chat": "whatever the model sent"}, contact="34600000000")
```

For a capability offered to `public_customer`, the argument declared with `scope: "conversation_contact"` is replaced by the
conversation contact. See `outside-audience.md`.

## Preview receipts

```python
from nutria_plugin import (
    PluginReceipt, ReceiptBindingError,
    assert_receipt_bindings, assert_server_receipt_bindings,
    assert_host_preserves_receipt,
)

receipt = PluginReceipt.model_validate(preview["receipt"])
assert_receipt_bindings(tool_input_schema, preview)
checked = assert_server_receipt_bindings(server_tools, {"create_shipment": preview})
assert_host_preserves_receipt(host_tool_result, preview, input_schema=tool_input_schema)
```

A tool argument marked `x-nutria-host-control` binds a top-level `receipt` field. The shared
`RECEIPT_CONFORMANCE_VECTORS` cover a populated receipt, a missing receipt, and empty fields. See
`reviewable-actions.md`.
