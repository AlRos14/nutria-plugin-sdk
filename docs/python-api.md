# Python API reference

SDK 0.17.0 exposes the strict schema 6.0 API.

```python
from nutria_plugin import (
    __version__,
    PluginManifest, PluginPaths, PluginScope, PluginRuntimeType,
    TaskTypeDescriptor, TaskTypeCoverage, RecommendedPower,
    RoutineDescriptor, RoutineSchedule,
    CapabilityDescriptor, CapabilityEffect, CapabilityExposure,
    RecommendedPermission,
    CapabilityRequirement, CapabilityInputBinding, CapabilityOutputBinding,
    ResourceBinding, ResourceType, ResourceTypeDescriptor,
    WorldProjectionDescriptor, WorldProviderDescriptor,
    PreparedActionDescriptor, IdempotencyDescriptor, CompletionDescriptor,
    NonCallableReason, AUDIENCE_VOCABULARY, PRIVATE_OUTPUT_CLASSES,
    ReviewableActionContract, ReviewableActionField, ReviewableActionMode,
    PluginAdminExtension, PluginAdminExtensionKind,
    PluginAdminExtensionPlacement,
    PluginAdminFlow, PluginAdminFlowKind, PluginAdminFlowPlacement,
    AccountsSpec, AccountMode, HealthSpec, ConnectionHealth,
    ConnectionHealthError, ConnectionHealthState, CONNECTION_HEALTH_MALFORMED,
    account_ref, account_environment, plugin_state_dir,
    connection_health, parse_connection_health,
    PluginBundleError, load_plugin_bundle, extract_plugin_bundle, validate_zip,
    PackagingError, scaffold_plugin, pack_plugin, validate_plugin_dir,
    SignatureStatus, generate_keypair, sign_manifest, verify_manifest,
    PluginReceipt, ReceiptBindingError, HOST_CONTROL_RECEIPT_FIELDS,
    RECEIPT_CONFORMANCE_VECTORS, required_receipt_fields,
    check_receipt_bindings, assert_receipt_bindings,
    assert_server_receipt_bindings, host_controlled_tools,
    assert_host_preserves_receipt,
    ArtifactSpec, ArtifactDescriptor, ArtifactPayload, ArtifactError,
    artifact_descriptor, artifact_descriptors,
    read_artifact_argument, read_artifact_arguments,
    CapabilityDomain, BUSINESS_DOMAIN_ROOTS, DEPRECATED_DOMAIN_ALIASES,
    canonical_domain, domain_root, is_valid_domain, normalize_domains,
    FamilyDefinition, FamilyVerb, FamilyField, FamilyConformanceVector,
    FamilyLookupError, load_family, family_verb, check_family_conformance,
    OperationFacts, ProviderUsageFact, provider_usage, extract_operation_facts,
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

A capability may declare `recommended_permission`
(`RecommendedPermission.WITHOUT_ASKING`, `RecommendedPermission.WITHOUT_ASKING_WHEN_REQUESTED`
or `RecommendedPermission.ASK`, default `None`): the plugin's recommendation, never a grant,
for whether the agent may act without asking a person. `WITHOUT_ASKING` covers scheduled or
background work too; `WITHOUT_ASKING_WHEN_REQUESTED` covers only a turn answering a person's
request, so recommend it for anything that spends money or provider quota. The Host decides
(and an administrator may later override it per brand). It is allowed only on
`effect: "write"` capabilities, and both without-asking values are rejected with a
`prepared_action` or an operator-profile role binding.
See [manifest.md](manifest.md) and [capability-authoring.md](capability-authoring.md).

A manifest may declare optional `task_types` (`TaskTypeDescriptor` list, default `None`):
the kinds of work the plugin does (its domains). Each task type covers the guides (`covers.skills`)
and/or tools (`covers.capabilities`) in which the plugin wants one power tier (`RecommendedPower`:
`habitual`, `alta` or `maxima`) to do the work; at least one capability or skill is required.
Entering a domain — loading a covered guide or calling a covered tool — makes the Host discard
lower-model work and restart on the domain's tier; a guide shared across kinds of work must stay
unmarked. Every covered capability must be declared in the same manifest, and each capability or
skill may belong to at most one task type. Skill names match `^[a-z][a-z0-9-]{0,63}$`; `validate`
and `pack` check that each covered skill exists as `skills/<name>/SKILL.md` with matching
frontmatter `name` (`task type <id> covers unknown skill <name>`). The plugin only suggests a
tier; central approves it and the client chooses. Reading it never authorizes a charge. When
absent, `task_types` is omitted by dumps that exclude `None` values (`to_file` and the documented
signing payload), and an absent `skills` list is omitted by dumps that exclude `None` or defaults,
so 0.15.0-shaped manifests keep byte-identical signing output.

A manifest may also declare optional `routines` (`RoutineDescriptor` list, default `None`):
recurring work born in one of the plugin's task types. The brand enables routines in its panel
and the Host creates the task at the scheduled time with `objective` as its objective text.
`RoutineDescriptor` has `id` (`<plugin_id with "-" replaced by "_">.<slug>`, unique among
routines), `task_type` (an id of a task type declared in the same manifest), `label` (same
locale rules as task type labels), `description` (1–500 characters), `objective` (1–1000
characters of plain text, used verbatim with no templating), `default_schedule` and
`default_enabled` (strict boolean, default `False`). `RoutineSchedule` has `cadence` (`daily`,
`weekly` or `monthly`), `time` (24-hour `HH:MM` in the brand's local time), `weekday` (`monday`
through `sunday`, required iff weekly and forbidden otherwise) and `day_of_month` (integer 1–28,
required iff monthly and forbidden otherwise).

```json
"routines": [{
  "id": "nutria_instagram.monday_report",
  "task_type": "nutria_instagram.report",
  "label": {"es": "Informe del lunes", "en": "Monday report"},
  "description": "Weekly Instagram report for the team group.",
  "objective": "Prepare last week's Instagram report for the team group.",
  "default_schedule": {"cadence": "weekly", "weekday": "monday", "time": "09:00"},
  "default_enabled": false
}]
```

## Accounts and per-account state

```python
from pathlib import Path
from nutria_plugin import account_ref, account_environment, plugin_state_dir

account = account_ref()                  # str | None
environment = account_environment()      # "production" or "sandbox"
state_dir = plugin_state_dir(Path("mcp_server") / ".state")
```

`plugin_state_dir` creates the directory and always prefers
`NUTRIA_PLUGIN_STATE_DIR` over the default. It raises `RuntimeError` when
neither exists, so a plugin never writes inside its installed package by
accident. `account_environment` defaults to `production` and raises
`ValueError` for any other value. The `manifest.accounts.mode` field is
`single` (default) or `multiple`.

## Connection health

```python
from nutria_plugin import (
    CONNECTION_HEALTH_MALFORMED,
    ConnectionHealthError,
    connection_health,
    parse_connection_health,
)

wire = connection_health(
    "reauthentication_required",
    "The provider rejected the stored credential.",
    human_action="Sign in again and update the plugin secret.",
    facts={"provider_status": 401},
)
health = parse_connection_health(wire)
```

`connection_health` stamps `checked_at` with the current UTC time. The object
has `state`, `checked_at`, `detail`, `human_action` and flat `facts` (at most 32
keys); `detail` and `human_action` are limited to 500 characters. Malformed
input raises `ConnectionHealthError` with code
`CONNECTION_HEALTH_MALFORMED`; the message names the invalid fields without
echoing their values. `parse_connection_health` accepts a decoded object or its
JSON object text. `manifest.health` is `HealthSpec(tool=..., interval_seconds=...)`,
with a default interval of 900 seconds and bounds of 60–86400.

## UNIX server operator profiles, entries, health facts and session facts

```python
from nutria_plugin import (
    OperatorLayer, OperatorProfile, OperatorSettingsSlot,
    OperatorConnectionMode, OperatorEntry, OperatorHealthFacts,
    check_operator_profiles, check_operator_entry,
    check_operator_health_facts, check_session_facts,
    normalize_operator_layer, operator_layer_name,
    operator_absolute_path, operator_path_within, operator_window_seconds,
    bind_operator_profile, structural_fingerprint, bound_fingerprint,
    parse_operator_entry, parse_operator_health_facts, parse_session_facts,
    OPERATOR_LAYER_NOT_GRANTED, OPERATOR_CERTIFICATE_EXPIRED,
    OPERATOR_ERROR_CODES,
)

violations = check_operator_profiles(
    manifest.operator_profiles,
    capabilities={capability.id: capability for capability in manifest.capabilities},
)
profile = manifest.operator_profiles[0]
profile.supports_layer(1)          # True when independent layer 1 is declared
profile.layer_config(1)            # declared limits/window, or the SDK default
profile.window_seconds(1, 1800)    # requested duration checked against the layer maximum
bound = bind_operator_profile(profile, settings_mapping)  # fills declared slots, re-validates
name = operator_layer_name(OperatorLayer.WORK)            # "work"
absolute = operator_absolute_path(profile.workspace_root, "uploads/report.txt")
entry = parse_operator_entry(entry_payload)
facts = parse_operator_health_facts(health_payload)
```

`check_operator_profile`/`check_operator_profiles` return stable `OPERATOR_PROFILE_*` codes;
`OperatorProfileError` (raised by `assert_operator_profiles`) and
`OperatorProfileBindingError` carry them in `.violations`. Since 0.17.0 a profile is a generic
UNIX server: optional `workspace_root` (absolute non-root path or `None`), retained `bulk_paths`,
`layer2_services`, optional typed `smoke_checks`, `roles`, `transports`, independent
`supported_layers` (0–3 are independent identity templates, never cumulative) and per-layer
limits/windows. There is no application kind/user/group or database field, and no website, git,
SQL or PHP requirement. Settings slots are only `workspace_root`, `site_urls`, `service` and
`log_path`. Old application/database/path/command catalogues are removed without a shim.

`OperatorEntry` carries the request fields `server_ref`, `profile_id`, `layer`, `justification`
and optional `window_seconds`, plus Host-frozen `host`, `bound_fingerprint`, `expires_at` and
optional `workspace_root`/`domain_ref`. Layers are independent and duration is validated against
the layer hard ceiling and the profile's `window_max_seconds`.
`OperatorHealthFacts` is the per-UNIX-identity account health contract: `profile_id`,
`server_ref`, `host`, `user`, `layer`, `connection_mode` (`existing`/`managed`), nullable
`workspace_root`, `bound_fingerprint`, `structural_fingerprint` and `guarantees`. `SessionFacts`
is also accepted inside `operation_facts.provider_receipt.session_facts` and lifted into the
typed field; see [unix-operator.md](unix-operator.md).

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

## Many-file artifact inputs

```python
from nutria_plugin import (
    ARTIFACT_TOTAL_TOO_LARGE, ArtifactError, ArtifactSpec,
    artifact_descriptors, read_artifact_arguments,
)

spec = ArtifactSpec(
    media_types=["application/pdf", "image/*"],
    max_bytes=5_000_000,
    delivery="inline_base64",
    max_items=10,
    max_total_bytes=20_000_000,
)
payloads = read_artifact_arguments(tool_argument, spec)  # verifies every file
descriptors = artifact_descriptors(tool_argument)        # frozen form, no content
```

`read_artifact_arguments` checks each element like `read_artifact_argument` and raises
`ArtifactError` with `ARTIFACT_TOO_MANY` or `ARTIFACT_TOTAL_TOO_LARGE` when the list exceeds the
spec. `artifact_descriptors` returns the descriptors without `content_base64`. A reviewable action
maps `ReviewableActionField.ATTACHMENTS` to such a list-valued input; see
`reviewable-actions.md`.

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

## Domains and capability families

```python
from nutria_plugin import (
    canonical_domain, domain_root, is_valid_domain, normalize_domains,
    load_family, family_verb, check_family_conformance,
)

canonical_domain("mrw")          # "shipping.mrw"; the manifest value is not rewritten
domain_root("shipping.mrw")      # "shipping"
is_valid_domain("shipping.acme") # True
normalize_domains(["mrw"])       # ("mrw",) plus a DeprecationWarning

family = load_family("shipping", 1)
verb = family_verb("shipping.shipment.create@1")
violations = check_family_conformance(capability)  # [] when every implements entry conforms
```

`normalize_domains` keeps the declared value (the Host reads it) and only warns for a 0.9 alias.
`check_family_conformance` returns stable codes such as `missing_family_input:<field>`,
`family_domain_outside_root:<verb>`, `family_effect_mismatch:<verb>` and
`family_completion_basis_mismatch:<verb>`; the full table is in
[capability-families.md](capability-families.md).

## Provider usage facts

```python
from nutria_plugin import provider_usage

fact = provider_usage(
    provider="openai",
    sku="gpt-image-2.6-sunburst:medium",
    units=1,
    unit="image",
    native_currency="USD",
    native_amount=0.04,
    cost_basis="reported",
    credential="OPENAI_API_KEY",
)
```

`ProviderUsageFact` validates the provider's SKU, units, native amount and currency, cost basis, credential
settings key and scalar metadata. Usage is observational, not a mutation or receipt. The Host decides who
pays from the owner of the named credential; plugins must not show platform-paid costs in user-visible
content. See [capability-authoring.md](capability-authoring.md#provider-usage-facts).

## Transmissions

`TransmissionContract`, `TransmissionRoute` and `TransmissionField` describe each
capability's communication surface. The broker module exposes synchronous `exchange`
and asynchronous `exchange_async`. Each takes a symbolic route id and a dictionary
of JSON data fields. The result is a dictionary from the Host. A missing channel,
refusal or invalid frame raises `TransmissionError`. A broken channel must not be
reused. The transport uses a four-byte network-order payload length followed by
one UTF-8 JSON object, bounded at 48 MiB. Duplicate keys and nonfinite numbers
are invalid. There is no network fallback.

The optional `http` extra supplies HTTPX for `nutria_plugin.broker_http.HostTransport`
and `AsyncHostTransport`. Each takes one route id. Use with `trust_env=False` and
`follow_redirects=False`. The Host receives `method`, `url`, `headers` as ordered
pairs and `body_base64`. It returns `status`, header pairs and a base64 body with
the corresponding content encoding. A credential binding must name one of the
manifest's declared secret keys.
