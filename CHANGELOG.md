# Changelog

## 0.16.0

Additive on top of 0.15.0: every 0.15.0 manifest keeps validating unchanged; manifest schema
`6.0` is unchanged. A manifest without `routines` and with capability-only `covers` keeps
byte-identical canonical signing output.

### Domains with guides and routines

Domains: task types cover guides (skills) as well as capabilities; each guide or capability belongs to at most one domain. Routines: plugin-declared recurring work born in one of its domains.

- `TaskTypeCoverage` gains optional `skills` and `capabilities` now defaults to `[]`; at least
  one capability or skill is required. Skill names match `^[a-z][a-z0-9-]{0,63}$` and both lists
  reject duplicates. A capability and a skill may each belong to at most one task type of the
  manifest (the error names both task types). The manifest still rejects unknown or foreign
  capabilities; `nutria-plugin validate` and `nutria-plugin pack` check every covered skill
  exists as `skills/<name>/SKILL.md` with a matching frontmatter `name`
  (`task type <id> covers unknown skill <name>`). Loading a covered guide or calling a covered
  tool enters the domain: the Host discards lower-model work and restarts on the domain's tier;
  a guide shared across kinds of work stays unmarked.
- Add optional `manifest.routines` (`list[RoutineDescriptor] | None`, default `None`) and export
  `RoutineDescriptor` and `RoutineSchedule` from `nutria_plugin`. Each routine has a fully
  qualified `id` under the plugin prefix, a `task_type` naming a task type declared in the same
  manifest, a `label` with the task type locale rules, a 1–500 character `description`, a
  1–1000 character plain-text `objective` used verbatim with no templating, a
  `default_schedule` (`daily`, `weekly` or `monthly`; 24-hour `HH:MM` brand local time;
  `weekday` required iff weekly; `day_of_month` 1–28 required iff monthly) and
  `default_enabled: bool = False`. The brand enables routines in its panel and the Host creates
  the task at the scheduled time.
- Absent `skills` is omitted from dumps that exclude `None` or defaults, and absent `routines`
  is omitted from dumps that exclude `None`, so 0.15.0-shaped manifests keep byte-identical
  canonical signing payloads.
- Update `docs/manifest.md`, the plugin authoring guide, the Python API reference, `README.md`
  and the example manifest; add domain/guide, routine, CLI skill-check and signing stability
  tests.
- Bump the package to `0.16.0`; no manifest schema change.

## 0.15.0

Additive on top of 0.14.0: every 0.14.0 manifest keeps validating unchanged; manifest schema
`6.0` is unchanged. A manifest without `task_types` serializes and signs identically.

### Task types and power tiers

- Add optional `manifest.task_types` (`list[TaskTypeDescriptor] | None`, default `None` = not
  stated) and export `TaskTypeDescriptor`, `TaskTypeCoverage` and `RecommendedPower` from
  `nutria_plugin`. Each descriptor declares a fully qualified `id`
  (`<plugin_id with "-" replaced by "_">.<slug>`, slug `^[a-z][a-z0-9_]{0,63}$`), a `label`
  map of locale to 1–80 character text with `es` or `en` present, a 1–500 character
  `description`, a `recommended_power` (`habitual`, `alta` or `maxima`) and `covers`
  (`TaskTypeCoverage.capabilities`, at least one). The field is additive; the plugin
  suggests a tier, central approves it, and the client chooses. Reading `task_types` never
  authorizes a charge.
- The manifest rejects duplicate task type ids, a task type id whose prefix does not match
  the declaring manifest's `id`, covered capabilities that are not declared in this
  manifest, a capability covered by more than one task type, and an empty list (omit the
  field or use `null`). Unknown keys are rejected on the descriptor and coverage.
- A manifest without `task_types` keeps byte-identical canonical signing output: the field
  defaults to `None` and dumps that exclude `None` values (`to_file`, the documented
  signing payload) omit it. Upgrade the Host before installing packages with this field.
- Update `docs/manifest.md`, the plugin authoring guide, the Python API reference, `README.md`
  and the example manifest; add validation, default, byte-identical canonical payload and
  JSON round-trip/signing tests.
- Bump the package to `0.15.0`; no manifest schema change.

## 0.14.0

- Schema 6.0 gains an optional transmission contract per capability. Declare local work or
  name each external receiver, protocol, phase, call budget and the source of each field.
  Older manifests retain unknown transmission status. Upgrade the Host before installing
  packages with this field. The contract does not grant data access.
- The broker module exchanges structured requests with the Host over an inherited descriptor.
  Providers must stop on refusal or loss of the channel. The SDK opens no network connection.
- Read operations retain their read authorization path. Writes and previews retain all
  existing approval and receipt requirements. See the [authoring guide](docs/plugin-authoring/README.md).

## 0.13.1

Additive on top of 0.13.0: every 0.13.0 manifest keeps validating unchanged; manifest schema
`6.0` is unchanged. The same field shipped in 0.12.3.

### Recommended permission

- Add optional `capability.recommended_permission` (`"without_asking"`,
  `"without_asking_when_requested"` or `"ask"`, default `None` = not stated) and export the
  `RecommendedPermission` type from `nutria_plugin`. It is a plugin recommendation, never a
  grant: the Host decides whether the agent may act without asking a person, and an
  administrator may later override it per brand. `"without_asking"` covers scheduled or
  background work too; `"without_asking_when_requested"` covers only a turn answering a
  person's request, so recommend it for anything that spends money or provider quota. There is
  no `safety` field.
- The field is allowed only on `effect: "write"` capabilities; any value on `read` or
  `external_write` is rejected. `"without_asking"` and `"without_asking_when_requested"` are
  also rejected when the capability declares a `prepared_action` or is bound to a role of an
  operator profile (those have their own approval path); `"ask"` stays allowed there. Errors
  name the capability and the recommended value that was rejected.
- `model_dump(mode="json")` includes the field (`null` when not stated); dumps that exclude
  `None` values (`to_file`, the documented signing payload) omit an unstated field, so an
  unchanged manifest keeps the same canonical payload that way.
- Update `docs/manifest.md`, `docs/capability-authoring.md`, the plugin authoring guide and the
  Python API reference; add validation, default and JSON round-trip tests.
- Bump the package to `0.13.1`; no manifest schema change.

## 0.13.0

Breaking for the operator block only (ADR-0022, level 2 by UNIX layers); manifest schema `6.0` is
unchanged and every non-operator manifest, operation fact and session fact keeps validating. The
0.12 path/operation operator schema never reached a production install, so it is removed without a
compatibility shim. This release also carries the 0.12.2 provider-usage facts below.

### Server profiles and layers

- Replace `OperatorDomainPath`, `OperatorPathOperation`, `OperatorUserMode`, the `OperatorCommand`
  catalogue with typed placeholders, `OperatorOnboarding`, `OperatorGitSpec`,
  `OperatorExternalLogTailCheck`, `render_operator_argv`, `operator_declared_path` and their error
  codes with **server profiles** (`OperatorProfile`): application kind
  (`wordpress`/`odoo`/`generic`), application user/group, `application_root`, git-excluded
  `bulk_paths`, `database` (`kind`/`name`), `layer2_services`, smoke checks, `supported_layers`,
  per-layer `layer_configs` (CPUQuota/MemoryMax/TasksMax and window default/maximum) and the role
  map. Windows are capped per layer (0/1 ≤ 2 h, 2 ≤ 1 h, 3 ≤ 30 min); a supported layer without a
  config uses the SDK defaults (`profile.layer_config(layer)`).
- Add `OperatorLayer` (`IntEnum` 0–3: observe/work/services/administration) with
  `normalize_operator_layer`, `operator_layer_name`, `OperatorLayerValue` (int or name in JSON)
  and `OperatorProfile.supports_layer`.
- Settings slots are renamed to the server fields (`application_root`, `application_user`,
  `application_group`, `database_name`, `site_urls`, `service`, `log_path`); `bind_operator_profile`,
  `structural_fingerprint` and `bound_fingerprint` keep their contract on the new names.
  `log_no_new_pattern` paths may now be absolute anywhere the layer user can read them.
- Add the runtime codes `OPERATOR_LAYER_NOT_GRANTED` and `OPERATOR_CERTIFICATE_EXPIRED` to
  `OPERATOR_ERROR_CODES` / `OperatorErrorCode`; the useful 0.12 codes (`OPERATOR_FILE_CLAIMED`,
  `OPERATOR_DOMAIN_DIRTY`, `OPERATOR_ROLLBACK_CONFLICT`, `OPERATOR_EXTERNAL_ORIGIN`,
  `OPERATOR_GRANT_EXCEEDED`, `OPERATOR_NOT_GRANTED`, `OPERATOR_ENTRY_EXPIRED`,
  `OPERATOR_ENTRY_REVOKED`) stay.
- Add optional `SessionFacts.db_backup_ref` / `db_backup_sha256` (a travelling pair, validated by
  `SESSION_FACTS_DB_BACKUP_INCOMPLETE`) for the layer 1+ database dump receipt.
- Rewrite the conformance vectors for profiles, paths and session facts; replace the
  `manifest_0_12_wp_child_theme.json` fixture with `manifest_0_13_wordpress_server.json`; add
  tests proving the old schema names are gone.
- Rewrite `docs/operator-profiles.md`, the operator sections of `docs/manifest.md`,
  `docs/python-api.md`, the plugin authoring guide (§4.8) and the WordPress/Odoo briefs.

## 0.12.2 (unreleased)

Additive: all 0.12.1 operation facts and plugin results keep validating unchanged; manifest schema
`6.0` is unchanged.

### Provider usage facts

- Add `ProviderUsageFact` and optional `OperationFacts.provider_usage` (at most 20 entries). A fact records
  provider, SKU, decimal units and optional unit, native currency and amount, cost basis, credential name,
  and up to 20 scalar metadata values. The amount is required for `reported` and `estimated`, and must be
  `None` for `unavailable`.
- Export `ProviderUsageFact` and `provider_usage(...)` from `nutria_plugin`. Usage facts are observational,
  not mutations or receipts, and validate on read and write capabilities. The Host attributes who pays from
  the owner of the named credential; plugins must not show platform-paid costs in user-visible content.
- Update the capability authoring guide, plugin authoring guide and Python API reference; add validation
  tests for fact fields, amount rules, limits and MCP read-result validation.

## 0.12.1

Additive: every 0.12.0 manifest and profile validates unchanged. This is the SDK row 4.2 follow-up
for settings-bound operator profiles.

### Settings slots and binding

- Add optional `operator_profiles[].settings_slots` with the closed slots `domain_root`, `owner`,
  `group`, `site_urls`, `service` and `external_log`.
- Add `bind_operator_profile(profile, settings)`: the one SDK boundary that fills declared slots and
  re-validates the result. Missing or malformed values raise `OperatorProfileBindingError` with
  stable `OPERATOR_PROFILE_BINDING_MISSING` / `OPERATOR_PROFILE_BINDING_INVALID` codes. No caller
  needs `model_construct` or a validator bypass.
- `site_urls` expands the one declared `url_status` template into stable per-URL check ids;
  `service` fills every `service_active`; `external_log` fills the new external-log check, or
  removes it when the setting is absent (an internal log can still use `log_no_new_pattern`).
- Add the explicit root domain path marker `OperatorDomainPath(path="/", root=True)` and
  `operator_declared_path(domain_root, domain_path)`. Runtime agent values still use
  `operator_absolute_path`; `"/"` is not a runtime alias for the domain root.
- Add `OperatorExternalLogTailCheck` (`external_log_tail`): an exact absolute file outside the
  domain, a pattern and a fixed argument-free `helper_command`. The helper command must exist, be
  `ro` and declare no placeholders.
- Add `structural_fingerprint(profile)` / `OperatorProfile.structural_fingerprint()` and
  `bound_fingerprint(profile)` / `OperatorProfile.bound_fingerprint()`. The structural hash
  replaces declared settings values with stable markers; the bound hash includes every bound value.
  `fingerprint()` remains the plain canonical profile hash.
- Add conformance vectors for the root marker, the external-log check and an unused settings slot;
  add binding/fingerprint tests.

### Documentation

- Update `docs/operator-profiles.md`, `docs/manifest.md`, `docs/python-api.md` and the plugin
  authoring guide for settings slots, the root marker, `external_log_tail` and the two fingerprints.
- Bump the package to `0.12.1`; no manifest schema change.

## 0.12.0

Additive: every 0.11 manifest and test keeps working unchanged; schema `6.0` is unchanged. This is
the SDK row 4.2 of ADR-0021 (level-2 server operator).

### Operator profiles

- Add optional `manifest.operator_profiles`, a list of `OperatorProfile` (`extra: forbid`) validated
  by one generic mechanism (`check_operator_profiles`). A profile declares `id`, the business
  `domain_ref`, supported `transports` (`ssh`, `ssm`), `domain_root`, `domain_paths` with the closed
  `operations` (`read`, `create`, `edit`, `delete`, `exec`) and `sticky`, `disposable_paths`,
  `onboarding` (`owner`, `group`), exact `commands`, `smoke_checks`, `git`, `claims_dir` and the nine
  `roles` (`open`, `read`, `write`, `delete`, `exec`, `close`, `rollback`, `reconcile`, `status`).
- Reject path traversal, empty segments, backslashes, absolute paths outside `domain_root`,
  duplicate paths/operations/ids, disposable paths outside a domain path, disposable/claims overlap,
  a claims directory outside the domain or not covered by a git exclude, and a git exclude that
  covers a domain path.
- Commands are argv arrays, never shell strings: the executable is literal; every dynamic part is a
  declared typed placeholder (`domain_root`, `domain_path`, `text`, `identifier`, `git_ref`,
  `commit_sha`, `integer`); shell metacharacters, unknown/unused/duplicate placeholders and a
  placeholder executable are rejected. Add `render_operator_argv` and stable
  `OperatorCommandError` codes.
- Add typed smoke checks `url_status` (`expected_codes`), `log_no_new_pattern` and `service_active`.
  Add `OperatorProfile.fingerprint()` for the Host grant comparison and `sticky_paths()` for the
  onboarding generator.
- Role targets must exist in the same manifest and must not be offered to `public_customer`.
- Add `operator_absolute_path` / `operator_path_within` for runtime path containment.

### Session facts

- Add typed `SessionFacts` (`entry_ref`, `files.created/modified/deleted`, `diff_artifact_ref`,
  `diff_sha256`, `commit_sha`, `previous_commit`, `claimed_paths`, `verification` with per-check
  results, `rollback` with `commit_sha`/`of_entry_ref`/`automatic`, `reconciliation_ref`).
- Add `OperationFacts.session_facts`; `provider_receipt.session_facts` is accepted and lifted into
  the typed field. A conflict is `SESSION_FACTS_CONFLICT`; a session verification that contradicts
  `OperationFacts.verification` is rejected.
- Derive the overall verification state from the checks: any mismatch is `mismatch`; otherwise any
  unavailable check (or no checks) is `unavailable`; all verified checks are `verified`. Diff and
  commit pairs travel together; a rollback fact must match the entry's own commit.
- Add `check_session_facts`, `parse_session_facts`, `extract_session_facts`, `SessionFactsError` and
  stable `SESSION_FACTS_*` codes.

### Runtime error codes

- Add the closed constants `OPERATOR_FILE_CLAIMED`, `OPERATOR_DOMAIN_DIRTY`,
  `OPERATOR_ROLLBACK_CONFLICT`, `OPERATOR_EXTERNAL_ORIGIN`, `OPERATOR_GRANT_EXCEEDED`,
  `OPERATOR_NOT_GRANTED`, `OPERATOR_ENTRY_EXPIRED` and `OPERATOR_ENTRY_REVOKED`, exported in
  `OPERATOR_ERROR_CODES` and typed as `OperatorErrorCode`.

### Conformance vectors and fixture

- Add `OPERATOR_PROFILE_CONFORMANCE_VECTORS`, `OPERATOR_PATH_CONFORMANCE_VECTORS` and
  `SESSION_FACTS_CONFORMANCE_VECTORS`.
- Add `tests/fixtures/manifest_0_12_wp_child_theme.json`, a complete sample manifest with a
  `wp-child-theme` profile and its role capabilities. It is a test fixture, not a shipped plugin.
- Add `tests/test_operator_profiles.py` and `tests/test_session_facts.py`.

### Documentation

- Add `docs/operator-profiles.md` (authoring guide, path/command/smoke/git/role rules, session facts
  and runtime codes), a `docs/manifest.md` section and validation rows, the plugin authoring guide
  sections 4.8 and 5.4, the Python API reference and the WordPress/Odoo briefs.
- Bump the package to `0.12.0`; no manifest schema change.

## 0.11.0
## 0.11.0 (unreleased)

Additive: every 0.10 manifest and test keeps working unchanged. Two delivery paths can now carry
several files: a single artifact input and the Host's customer-message drafts.

### Many files in one artifact input

- Add optional `capability.inputs[].many` (default `false`). It is accepted only on an artifact-spec
  input (`kind: resource`, `resource_type: artifact`, `artifact` present): the agent supplies a list of
  World artifact references, the Host delivers a list of the same wire objects, and a prepared action
  freezes a list of descriptors.
- Add `ArtifactSpec.max_items` (1 through 20, default 10) and `ArtifactSpec.max_total_bytes`
  (at most `MAX_ARTIFACT_BYTES * max_items`; `None` means only the per-file `max_bytes`).
- Add `read_artifact_arguments(values, spec)` and `artifact_descriptors(values)`. The first verifies
  every file like `read_artifact_argument` and adds `ARTIFACT_TOO_MANY` and
  `ARTIFACT_TOTAL_TOO_LARGE` to `ArtifactErrorCode`.
- `check_prepared_preview` compares a list-valued artifact input element-wise by descriptor: another
  order or count is a changed supplied value, and content in any element remains
  `PREVIEW_ARTIFACT_CONTENT_FROZEN`. New shared `PREVIEW_CONFORMANCE_VECTORS` cover same, reordered,
  extra-element and content-echoing lists.

### Attachments in reviewable actions

- Add `ReviewableActionField.ATTACHMENTS` (`"attachments"`). A contract may map it only onto a delivery
  argument that is an artifact-spec input with `many: true`; the manifest validates the cross-reference
  with the other `argument_map` entries.
- Document the Host draft contract: it holds World artifact references, approval shows each file's name,
  size and short SHA-256, delivery freezes the descriptors and resolves the files, and the plugin
  verifies them with `read_artifact_arguments` before any effect.

### Documentation and tests

- Update the plugin authoring guide (artifacts, previews, reviewable actions, helpers), the manifest,
  capability and reviewable-action references, the Python API reference and the email brief.
- Add tests for `many` validation, the artifact list limits and error codes, list preview comparison,
  the `attachments` cross-reference and a 0.10 manifest fixture.

## 0.10.0 (unreleased)

Additive: every 0.9 manifest keeps validating and declaring a 0.9 provider domain exactly as written.
This section contains delivery A (domains and families) and delivery B (accounts and connection
health).

### Domains in a tree

- Domains are now a tree: closed business roots (`products`, `orders`, `shipping`, `messaging`,
  `tasks`, `content`, `erp`, `external`) and one provider subdomain per plugin, `<root>.<slug>`.
  The SDK validates the root and the slug pattern, never the provider name.
- The 0.9 provider ids `mrw`, `whatsapp`, `email` and `trello` remain valid **as declared** as
  deprecated aliases until 1.0. Validation emits `DeprecationWarning`; `normalize_domains` does not
  rewrite the value, so a 0.9 Host keeps reading it.
- Add `BUSINESS_DOMAIN_ROOTS`, `DEPRECATED_DOMAIN_ALIASES`, `domain_root`, `canonical_domain` and
  `is_valid_domain`. Add Spanish labels for the new roots. A bare family root is claimed by
  implementing a verb of that family; other capabilities use a provider subdomain.
- Mark the provider-named `ResourceType` members (`email_*`, `whatsapp_*`, `trello_*`, `mrw_*`) as
  deprecated in their docstring and docs. They remain accepted unchanged until 1.0 and emit no warning
  in 0.10; plugins declare namespaced resource types in `world_providers`.

### Capability families

- Package family data as `src/nutria_plugin/families/<root>.json` (shipped in the wheel) and validate
  it with `FamilyDefinition`/`FamilyVerb` models (`extra: forbid`).
- Add optional `capability.implements: ["<verb id>@<major>"]` (default empty). Every entry is checked
  when the manifest loads: the verb exists at that major, the domain tree contains the family root,
  the effect and completion basis match, and declared inputs/outputs cover every required field with
  the same `data_class`.
- Add `load_family(root, major)`, `family_verb(verb_ref)` and
  `check_family_conformance(capability)`, with stable violation codes
  (`unknown_family_verb`, `unknown_family_major`, `missing_family_input`,
  `incompatible_family_output_data_class`, `family_effect_mismatch`, ...).
- Publish the `shipping@1` family with only the fields its fixed consumer reads: tracking
  (`shipment_id`, normalized `status` including `delivered` and `incident`, `status_time`,
  `tracking_reference`), create (minimal recipient and package fields), cancel, label as an
  `application/pdf` artifact and the optional carrier confirmation. Every field names its source file
  in the family data.
- Add `tests/test_domains_tree.py` and `tests/test_families.py`, including a 0.9 manifest fixture with
  `domains: ["mrw"]`.

### Accounts

- Add optional `accounts: {"mode": "single" | "multiple"}` (`AccountsSpec`, `extra: forbid`); absent
  means `single`, today's behaviour, and the SDK adds no other validation.
- Document the Host runtime: one plugin process per account, with `NUTRIA_ACCOUNT_REF`,
  `NUTRIA_ACCOUNT_ENVIRONMENT` (`production` | `sandbox`) and `NUTRIA_PLUGIN_STATE_DIR`. Export the three
  names as constants.
- Add `nutria_plugin.runtime`: `account_ref()`, `account_environment()` (production when unset; any other
  value raises `ValueError`) and `plugin_state_dir(default)`. The Host state directory always wins, is
  created when missing, and is used for every local file; without a variable or a default the helper
  raises instead of writing inside the installed package.

### Connection health

- Add optional `health: {"tool": "<tool>", "interval_seconds": 900}`. The tool pattern matches
  capability tool names, the interval is bounded to 60–86400 seconds, and the tool must be one of the
  manifest's declared capability tools.
- Add `ConnectionHealth` (`extra: forbid`): the five states `ok`, `degraded`,
  `reauthentication_required`, `unreachable` and `misconfigured`; timezone-aware `checked_at` (ISO string
  on the wire); `detail` and `human_action` up to 500 characters; and at most 32 flat, scalar `facts`.
  `detail` is model-safe text and never contains a secret.
- Add `connection_health(state, detail, *, human_action=None, facts=None)` and
  `parse_connection_health(value)`. Malformed input raises `ConnectionHealthError` with the stable code
  `CONNECTION_HEALTH_MALFORMED`; its message names fields without echoing values.
- Document the health-tool rules: read-only, cheap, no mutation, no aggressive login retries
  (account lock-outs), `reauthentication_required` for rejected credentials, `unreachable` for network
  failure and `misconfigured` for missing settings or secrets.
- Add `tests/test_accounts.py` and `tests/test_health.py`, including the 0.9 fixture without the new
  fields.

### Documentation

- Add the plugin authoring guide (`docs/plugin-authoring/`): guide, plugin inventory and briefs for the
  email, WordPress+Woo, Odoo and Correos plugins.
- Add `tests/test_authoring_guide_drift.py` and `CONTRIBUTING.md`: SDK changes must update the guide.
- Update `docs/capability-families.md` (data format, validator, `shipping@1`), the plugin authoring
  guide (accounts and connection health), the capability and manifest references and the Python API
  reference.

## 0.9.0

Additive: every 0.8.0 manifest keeps validating. An `artifact` input or output without the new spec
stays a plain World reference.

- Files as capability input and output: optional `ArtifactSpec` (`media_types`, `max_bytes`,
  `delivery: inline_base64`) on `artifact` inputs and outputs, and the shared 25 MiB
  `MAX_ARTIFACT_BYTES` limit (same as the Host artifact store).
- Add `ArtifactFile`, `ArtifactDescriptor`, `ArtifactPayload`, `artifact_descriptor`,
  `read_artifact_argument`, `verify_artifact_output`, `media_type_accepted`, `ArtifactError`, and
  `artifact_output`. Input helpers validate strict
  base64, size, media type, and SHA-256 before plugin effects; prepared actions contain descriptors
  without payload bytes.
- Extend prepared-preview conformance to compare artifact descriptors and reject
  `preview_artifact_content_frozen` snapshots.
- Validate base64, media type, size and SHA-256 of artifact outputs that declare a spec. Export `ARTIFACT_OUTPUT_CONFORMANCE_VECTORS`.
- Update the plugin authoring guide, capability reference, manifest reference, and drift checks for
  artifact contracts and helpers.

## 0.8.0

Breaking for manifests that relied on the older, looser audience rules; additive for receipt-aware plugins.

- Model the prepared-preview receipt. `PluginReceipt` describes the top-level `receipt` object;
  `HOST_CONTROL_RECEIPT_FIELDS` maps `prepared_action.state_fingerprint` and
  `prepared_action.normalized_effect_fingerprint` to `state_fingerprint` and
  `normalized_effect_fingerprint`; `required_receipt_fields` reads both per-argument
  `x-nutria-host-control` markers and projected `metadata.host_control_bindings`.
- Add `check_receipt_bindings` and `assert_receipt_bindings`; the latter raises `ReceiptBindingError`
  naming every missing or empty field. Add `RECEIPT_CONFORMANCE_VECTORS` next to the existing preview
  vectors.
- Add `assert_server_receipt_bindings`/`host_controlled_tools` for plugin tests over every tool whose
  schema declares a host-control marker, and dependency-free `assert_host_preserves_receipt` for Host
  adapter tests.
- Enforce the closed audience vocabulary (`public_customer`, `private_internal`, `team_internal`).
  Unknown audience values now fail validation.
- Treat `personal_identifier` as a private output class, like the Host. A `public_customer` capability
  returning `personal_identifier`, `personal_content`, or `special_category` must scope an input to the
  conversation contact.
- Require the `public_customer` audience when an input declares `scope: "conversation_contact"`.
- `__version__` now comes from package metadata (or the adjacent `pyproject.toml` in a source
  checkout), with a test that it equals the project version.
- Remove unused `PreparationToolContract` and `normalize_capability_map`.

### Migration notes

- A `public_customer` capability that returns `personal_identifier` without a conversation-scoped input
  is now rejected. Either scope the contact input or drop `public_customer` from its audience. MRW
  `mrw.shipments.status` is one such capability in 0.8.9-beta.
- A capability that declares `scope: "conversation_contact"` must also declare `public_customer`;
  internal-only capabilities cannot use the scope.
- Replace any audience value outside the three-name vocabulary; `everyone` and similar values are
  invalid.
- Plugins importing `PreparationToolContract` or calling `normalize_capability_map` must remove those
  references; both were unused and are gone.
- A plugin that had pinned `nutria-plugin>=0.6.1` inherits these stricter rules on upgrade; validate
  before publishing.

## 0.7.0

Additive; manifests that do not use the new field are unchanged.

- Add `scope: "conversation_contact"` on a capability value input: the argument that names the person the conversation is with.
  In a `public_customer` turn the host sets it itself, so neither the model nor the outside person chooses whose data is read.
- New validators: only a `personal_identifier` value input of a read capability can be scoped (one per capability); a
  `public_customer` capability must be a read, must not take another person-identifying input, and must scope an input when it
  returns personal or special-category content.
- Add `nutria_plugin.conversation_scope` (`scoped_argument`, `offered_to_outside_audience`, `apply_conversation_scope`): the one
  definition of the pinning rule for hosts and plugin tests. See `docs/outside-audience.md`.

## 0.6.3

Additive.

- Add `nutria_plugin.ownership`: `OwnerKind` (`human`, `agent`, `customer_service`), `ConversationOwnership` and
  `ownership_from_event_payload`. One definition of who answers an outside person (priority human > agent > customer service,
  a person's lock holds against every agent). Channel plugins report it as `conversation_ownership` in each inbound event;
  the keys older plugins send (`ownership_state`, `human_owned`, `reply_blocked`) are still read. See `docs/conversation-ownership.md`.

## 0.6.2

Additive.

- Add the `external` capability domain (label "Servicios externos") for capabilities generated from client-connected
  MCP servers that no plugin describes.

## 0.6.1

Additive; manifests that do not use the new field are unchanged.

- Add optional `provider_default_arguments` on capabilities with a `prepared_action`: optional declared
  inputs that the provider fills with its own default. Validated by `nutria-plugin validate`.
- Add `check_prepared_preview` and `PREVIEW_CONFORMANCE_VECTORS`: one definition of the exact-preview
  rule (snapshot arguments are declared tool arguments, required ones present, supplied ones echoed)
  for plugin tests and hosts.
- Document the preview rule and the `x-nutria-host-control` schema key.

## 0.6.0

Breaking: manifest schema 6.0 (5.0 is rejected). See `docs/migration-6.0.md`.

- Add required `effect_scope` (`agent_local`, `internal_state`, `lifecycle`, `world`),
  orthogonal to `effect`.
- Make completion explicit: every non-read capability declares `evidence: none` or
  `evidence: declared` with `receipts`, `basis` and `targets`. Hosts no longer synthesize
  write receipts. Reads cannot declare completion.
- Replace input `sensitivity` with `data_class` (six classes) on inputs and outputs.
- Add `OperationFacts` and `validate_operation_facts`: handlers report facts; the host
  classifies. Proves a declared completion is producible.
- Reject skill frontmatter `triggers` (new `SkillFrontmatter`), in bundles too.
- Add `nutria-plugin migrate` (5.0 to 6.0 with review report).
- New validators: external writes live in the `world` scope, model-exposed world writes
  need declared evidence and idempotency, agent-local capabilities cannot declare evidence.
- Add provider-neutral hierarchical attribute operations (`nutria_plugin.hierarchy`):
  `OperationScope` (`self`, `selected_children`, `all_children`), `AttributeOperation` (with
  current-operation `overrides`), `apply_attribute_operation` (reference semantics: a global assignment
  replaces earlier child values; exceptions are not durable), `EffectiveAttributeState` (canonical
  readback with factual `provider_representation`) and the optional capability field
  `hierarchical_attributes`. `TargetFact` gains optional `effective_values` and
  `provider_representation`. Additive: no existing 6.0 manifest changes meaning.

## 0.5.0

- Replace manifest schema 4.0 with schema 5.0.
- Require every capability to declare one or more stable `CapabilityDomain`
  identifiers.
- Export the shared domain registry and reject unknown or duplicate domains.

## 0.4.2

- Add the generic `requires_provenance` input-binding semantic while keeping
  manifest schema version 4.0.
- Keep personal-data sensitivity independent from accepted provenance origins;
  personal inputs no longer implicitly require `current_user` authority.

## 0.4.1

- Allow a reviewable action's optional preparation helper to expose the actual
  read/write envelope operation without falsely claiming a host-owned
  `prepared_action` output.

## 0.4.0

- Replace the `prepare` effect with structural `prepared_action` outputs and the
  capability's actual `read` or `write` mutation scope.
- Resolve `requirements.task_context` universally with `optional` as the default
  and support the `required | optional | forbidden` tri-state.
- Allow host-owned task resources as capability outputs without requiring an
  external world provider to claim them.
- Accept only manifest schema 4.0; no legacy schema behavior is retained.

## 0.3.2

- Add transport-neutral MCP result normalization for FastMCP scalar JSON envelopes.
- Add declared-output projection and cardinality conformance helpers for plugin and host tests.
- Document protocol-level validation in addition to static manifest validation.

## 0.3.1

- Create missing parent directories for explicit plugin package output paths.

## 0.3.0

- Replace adapter-specific prepared actions with one portable exact-preview protocol.
- Require typed value/resource inputs with explicit origin and sensitivity.
- Require JSON result paths for model-visible read outputs and reject schema 2.2.

## 0.2.3

- Make manifest schema 2.2 the only accepted plugin contract.
- Require every manifest to declare typed capabilities and world providers.
- Require explicit capability authority, audience, task-context, and exposure.
- Replace model-callability and compatibility metadata with strict exposure and
  safe non-callability reasons.
- Require task context for task-owned resources and matching providers for all
  connection-backed capabilities.
- Tighten reviewable external writes, immutable envelope mappings,
  idempotency, and completion receipt validation.

## 0.2.2

- Add backward-compatible schema-2.1 capability exposure and safe non-callability metadata.
- Add prepared-action, idempotency, and completion receipt contracts.
- Require model-selectable external writes to declare all execution safety contracts.

## 0.2.1

- Add manifest schema `2.1` with typed world providers, custom resource types,
  stable identity fields, safe projections, and provider capability references.
- Keep schema `2.0` compatible and export the new provider descriptor models.
- Scaffold new plugins with schema `2.1` while preserving the 0.3.0 roadmap.

## 0.2.0

- Make manifest schema `2.0` the single production schema.
- Add typed capability/resource descriptors and host-only external writes.
- Replace native reviewable-action tool names with capability references.
- Validate capability references, typed bindings, and pure preparation adapters.
- Export all capability and resource models from `nutria_plugin`.

All notable changes to `nutria-plugin` are documented here.

Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versioning: [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [Unreleased]

### Documentation

- **Database-backed plugin rules** — `docs/security.md` now documents the
  standard for plugins with local state: keep small SQLite stores
  dependency-light, use bound parameters for all user/LLM-controlled values,
  avoid interpolated SQL, centralize database access, and reserve SQLAlchemy for
  plugins that need ORM/migration capabilities.
- **Store-scoped settings fields** — `README.md` and `docs/manifest.md` now
  document the host-specific `x-nutria-store-scoped` settings schema contract
  for plugins that need one admin field per loaded store plus a `default`
  fallback.

---

## [0.0.1.5b0] — 2026-04-15

### Added

- **Declarative admin extensions** — `PluginManifest` now accepts
  `admin_extensions`, a host-rendered frontend extension contract that lets
  plugins declare safe operator-facing views for the Nutria admin UI.
- **New manifest models** — added `PluginAdminExtension`,
  `PluginAdminExtensionPlacement`, and `PluginAdminExtensionKind` to the shared
  SDK schema so plugin authors can package frontend extensions without shipping
  arbitrary browser code.

### Documentation

- **`docs/admin-extensions.md`**: new guide describing the host-rendered admin
  extension model, supported placements/kinds, schema-file layout, and the
  recommended packaging pattern for plugin-provided operator views.
- **`docs/manifest.md`**: documented the `admin_extensions` field and its safe
  `schema_path` contract.
- **`docs/index.md`**: updated the documentation version and added the new admin
  extensions guide to the index.

### Notes

- This release is the SDK-side foundation for plugin-driven frontend extension.
  The first concrete consumer is the `nutria-email` plugin's Email Audit panel.
- Requested release label: `0.0.1.5b`; published Python package version is
  normalized to `0.0.1.5b0` under PEP 440.

---

## [0.0.1.3a1] — 2026-03-13

### Changed

- **`packaging.py`**: `mcp_server/requirements.txt` is now silently excluded
  from plugin ZIPs at pack time (both `_collect_plugin_files` and
  `validate_plugin_dir`). Bundling a requirements file inside `mcp_server/`
  would create a misleading expectation that it is auto-installed, which is a
  critical supply-chain risk for marketplace plugins. Plugin MCP server
  dependencies must be installed by the server operator in the host environment.

### Documentation

- **`docs/security.md`**: Added "Dependency management" section explaining the
  rationale for excluding `requirements.txt`, the standard runtime model, and
  the roadmap for per-plugin venv support (marketplace Option D). Corrected the
  "Allowed extensions" section — `.py` is allowed in `mcp_server/` for
  `remote_mcp` plugins (exception not previously documented).

---

## [0.0.1-alpha] — 2025-03-08

Initial alpha release. API and file format are not yet stable.

### Added

**Manifest model (`manifest.py`)**
- `PluginManifest` — Pydantic v2 model for `plugin.json` with strict validation
- Fields: `id`, `name`, `version`, `description`, `author`, `runtime_types`,
  `default_scope`, `compatibility`, `paths`, `required_secrets`,
  `remote_endpoints`, `capabilities`, `tags`, `homepage`, `license`, `signature`
- `PluginRuntimeType` enum: `remote_mcp`, `declarative_api`, `openapi_bridge`, `soap_bridge`
- `PluginScope` enum: `platform`, `store`, `persona`
- `PluginCompatibility` model with semver-validated `min_nutria_version` / `max_nutria_version`
- `PluginPaths` model for overriding default component paths
- `PluginManifest.from_file()`, `from_json_bytes()`, `to_file()` helpers

**Bundle operations (`bundle.py`)**
- `load_plugin_bundle(data: bytes) -> PluginManifest` — parse and validate a plugin ZIP
- `extract_plugin_bundle(data: bytes, target_dir: Path) -> PluginManifest` — safe extraction
- `validate_zip(data: bytes) -> list[str]` — non-extracting ZIP validation
- `PluginBundleError` exception
- Decompression bomb guard: 100 MB uncompressed size limit
- Extension allowlist: `.json .md .yaml .yml .txt .png .jpg .jpeg .svg .ico .pdf .wsdl .xsd .xml .csv`
- Path traversal prevention via `PurePosixPath` normalization
- Maximum ZIP size: 20 MB

**Packaging (`packaging.py`)**
- `scaffold_plugin(plugin_id, name, target_dir)` — create standard plugin directory
- `pack_plugin(plugin_dir, output_path, sign, private_key_pem) -> Path` — validate and pack
- `validate_plugin_dir(plugin_dir) -> list[str]` — directory validation (hidden files skipped)
- `PackagingError` exception
- Symlink rejection at pack time
- Hidden file skipping (consistent between `validate_plugin_dir` and `pack_plugin`)

**Signing (`signing.py`)**
- `generate_keypair() -> tuple[str, str]` — ECDSA P-256 key pair generation
- `sign_manifest(manifest: dict, private_key_pem: str) -> str` — sign and return hex DER signature
- `verify_manifest(manifest: dict) -> SignatureStatus` — verify against `NUTRIA_PLUGIN_TRUSTED_KEYS`
- `SignatureStatus` enum: `VERIFIED`, `UNSIGNED`, `INVALID`, `UNTRUSTED`, `MISSING`
- Canonical payload serialization (sorted keys, no `signature` field, no whitespace)
- `NUTRIA_PLUGIN_TRUSTED_KEYS` env var for trusted public key list

**CLI (`cli.py`)**
- `nutria-plugin new <id>` — scaffold plugin directory
- `nutria-plugin validate [dir]` — validate plugin directory
- `nutria-plugin pack [dir]` — validate and pack to ZIP
- `nutria-plugin sign [manifest] --key <pem>` — sign manifest in-place
- `nutria-plugin keygen [--out <stem>]` — generate ECDSA P-256 key pair
- `--key` flag on `pack` for inline sign-and-pack
- `--output`/`-o` flag on `pack` for custom output path

**Documentation**
- `docs/index.md` — overview and navigation
- `docs/quickstart.md` — first plugin in 5 minutes
- `docs/manifest.md` — complete `plugin.json` field reference
- `docs/connection-types.md` — all 4 runtime types with annotated examples
- `docs/skill-format.md` — `SKILL.md` frontmatter schema and authoring guide
- `docs/security.md` — signing, trust policies, ZIP safety, secrets
- `docs/cli.md` — all CLI commands and flags
- `docs/python-api.md` — Python API reference

**Security hardening**
- SSRF protection: `remote_endpoints` blocks loopback, private, link-local, reserved IPs
- Decompression bomb: 100 MB limit on `ZipInfo.file_size` before extraction
- Symlink blocking: `PackagingError` raised on any symlink in plugin source
- Extension allowlist (not blocklist)
- CLI `keygen --out` path traversal prevention (output path must be within CWD)
- `_safe_zip_path`: checks `".." in path.parts` on normalized `PurePosixPath`

### Notes

- This is an alpha release. Manifest schema, connection file format, and
  Python API may change before `0.1.0`.
- `declarative_api` connection file format is not yet formally versioned.
- WSDL/OpenAPI bridge tool name conventions are established but the bridge
  runtime is implemented in the ChatBotNutralia host, not this package.
