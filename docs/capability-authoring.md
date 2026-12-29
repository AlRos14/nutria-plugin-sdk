# Capability author guide (schema 6.0)

This guide explains how to declare a capability so the Host can project, authorize, classify and disclose
it without any plugin-specific code. The authoritative field reference is [manifest.md](manifest.md);
migration from 5.0 is in [migration-6.0.md](migration-6.0.md).

## 1. Effect and effect scope

`effect` says whether something changes; `effect_scope` says where.

| `effect` | Meaning |
| --- | --- |
| `read` | Observes. Never declares `completion` or a world `prepared_action`. |
| `write` | Changes state. |
| `external_write` | Changes something outside the system (a message, a shipment). Scope must be `world`. |

| `effect_scope` | Use for |
| --- | --- |
| `agent_local` | Navigation, notes and other Principal-only state. No completion evidence. |
| `internal_state` | Nutria's own records. |
| `lifecycle` | Tasks, Interactions, PreparedActions. |
| `world` | Business systems and people. |

## 2. Completion

Every non-read capability declares `completion` explicitly:

```json
"completion": {
  "evidence": "declared",
  "receipts": ["shipment.created"],
  "basis": "provider_outcome",
  "targets": "single"
}
```

- `evidence: "none"` means the capability never proves completion; it must not list receipts, basis or targets.
- `basis` is how the provider proves it: `provider_outcome` (the provider's own success), `confirmed_mutation`,
  `verified_readback` (read the target back), `delivery_confirmation`, or `prepared_action` (a preview).
- `targets: "all_requested"` means every requested target must succeed; one success out of ten is `partial`.
- Model-selectable world writes must declare evidence and execution idempotency.

## 2.1 Recommended permission

On an `effect: "write"` capability you may declare `recommended_permission`:
`"without_asking"`, `"without_asking_when_requested"`, or `"ask"` (the `RecommendedPermission`
type). It is only a recommendation — never a grant. The Host decides whether the agent may act
without asking a person, and an administrator will later be able to override the recommendation
per brand. Omit it (the default is `None`, not stated) and the Host treats the capability as
it did before this field existed.

Choose the value by what a person would want to confirm:

- `"without_asking"` — free internal work: drafts and the plugin's own records, saving a
  draft, updating a label or filter the plugin keeps for itself. Nothing that leaves the
  plugin's own state. The agent may act without asking a person, also in scheduled or
  background work.
- `"without_asking_when_requested"` — anything that spends money or provider quota. The agent
  may act without asking, but only in a turn that answers a person's request.
- `"ask"` — moving, renaming, deleting, approving, or anything a person would want to confirm
  before it happens.

Effects outside the company never use it. The field is allowed only on `effect: "write"`: any
value on a `read` or an `external_write` capability is rejected. Both without-asking values
are also rejected when the capability declares a `prepared_action` or is bound to a role of an
operator profile, because those paths already carry their own approval; declare `"ask"` there
if you want to state a recommendation at all.

## 3. Operation facts (what handlers return)

Handlers report facts, never "completed". Return them in `structuredContent.operation_facts`:

```json
{
  "provider_outcome": "succeeded",
  "mutation": "confirmed",
  "verification": "verified",
  "receipt_kinds": ["shipment.created"],
  "targets": [{"target_ref": "SHP-1", "outcome": "succeeded"}],
  "provider_receipt": {"shipment_id": "SHP-1"}
}
```

The Host's ReceiptClassifier combines the declared contract and these facts into `completed`, `partial`,
`accepted`, `uncertain`, `failed`, `prepared`, `observed` or `not_applicable`. A write whose declared proof is
missing becomes `uncertain` and must be reconciled before any retry. `validate_operation_facts` rejects
contradictions (see the error table).

A level-2 UNIX server operator close adds a typed `session_facts` object to these facts (entry,
file counts, diff, commits, verification and rollback). It may be the top-level `session_facts`
or arrive under `provider_receipt`; `OperationFacts` validates and lifts it. See
[unix-operator.md](unix-operator.md); the model is `src/nutria_plugin/operation_facts.py::OperationFacts`.

### Provider usage facts

`OperationFacts.provider_usage` optionally reports what an external provider used and charged for this
operation. It is an observational fact, not a mutation, receipt or completion signal, and it is allowed
on both read and write capabilities. For example:

```json
{
  "provider_usage": [{
    "provider": "openai",
    "sku": "gpt-image-2.6-sunburst:medium",
    "units": 1,
    "unit": "image",
    "native_currency": "USD",
    "native_amount": 0.04,
    "cost_basis": "reported",
    "credential": "OPENAI_API_KEY",
    "metadata": {"quality": "medium"}
  }]
}
```

`ProviderUsageFact` has a provider id, SKU, positive decimal units, optional unit, native currency and
amount, a cost basis (`reported`, `estimated` or `unavailable`), the credential settings key, and up to
20 scalar metadata entries. Report an amount for `reported` and `estimated`; use `unavailable` with a
null or omitted amount when the provider did not supply one. `credential` names the secret, never its
value. The Host decides who pays from the owner of that credential. The plugin must not show
platform-paid costs in any user-visible content.

## 4. Data classification

Every input and output declares `data_class`:

| `data_class` | Examples |
| --- | --- |
| `non_personal` | Catalogue data, public web content |
| `business_resource_identifier` | Product or order ids |
| `operational_identifier` | Task, card or prepared-action handles |
| `personal_identifier` | Phone, email, address, recipient |
| `personal_content` | Message bodies, notes, documents about people |
| `special_category` | Health and other special categories |

The Host decides what reaches the inference provider from these classes, the tenant policy and the provider's
retention posture. It never guesses from field names, so classify honestly: an output that may carry
personal text is `personal_content`.

## 4.1 Artifact inputs and outputs

A `kind: resource` binding with `resource_type: artifact` is a plain World reference (no bytes) unless
it declares an `artifact` specification (`src/nutria_plugin/capabilities.py::ArtifactSpec`); with it
the Host delivers the file content. The specification requires a
non-empty `media_types` list, `max_bytes` from 1 through `MAX_ARTIFACT_BYTES` (25 MiB), and
`delivery: inline_base64`. Each media type is an exact MIME type such as `application/pdf` or a major
wildcard such as `image/*`. A different resource type cannot declare `artifact`.

`input.many: true` (only on an artifact input that declares the spec) makes the argument a list of
files: the agent supplies a list of World artifact references, the Host delivers a list of wire objects,
and a prepared action freezes a list of descriptors. `ArtifactSpec.max_items` (1 through 20, default 10)
bounds the list and `max_total_bytes` (at most `MAX_ARTIFACT_BYTES * max_items`, `None` for no total cap)
bounds the decoded total.

The Agent supplies only the artifact reference. The Host resolves it in the authorized scope and
passes the plugin `{artifact_ref, sha256, media_type, byte_size, name, content_base64}` during preview
and execution. Plugins should call `read_artifact_argument(value, spec)` from
`src/nutria_plugin/artifacts.py` before any effect. It strictly decodes base64 and checks the media
type, maximum size, byte size and SHA-256. A list-valued input uses
`read_artifact_arguments(values, spec)`, which applies the same checks to every element and enforces
`max_items` and `max_total_bytes`. `ArtifactError.code` is one of
`ARTIFACT_MISSING_CONTENT`, `ARTIFACT_SHA256_MISMATCH`, `ARTIFACT_SIZE_MISMATCH`,
`ARTIFACT_TOO_LARGE`, `ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED`, `ARTIFACT_MALFORMED`, `ARTIFACT_TOO_MANY`,
or `ARTIFACT_TOTAL_TOO_LARGE`.

Prepared actions retain an `ArtifactDescriptor` (`artifact_ref`, `sha256`, `media_type`, `byte_size`,
`name`) and never file bytes; a list-valued input retains a list of them in order. A preview echoes
that descriptor without `content_base64`; the Host rejects an echoed payload with
`PREVIEW_ARTIFACT_CONTENT_FROZEN`. For a list, preview conformance compares element-wise by descriptor,
so another order or count is a changed value. The approval view can identify the file by name, size and
a short SHA-256.

An artifact output binding (`resource_type: artifact`) that declares `artifact` (the same
`ArtifactSpec`) returns `{name, media_type, byte_size, sha256, content_base64}`; with
`output.many: true`, a list of them. `artifact_output(name, media_type, content)` builds the object and
`verify_artifact_output(value, spec)` checks it; result validation checks base64, media type, maximum
size, byte size and SHA-256. The Host stores the file and gives the model only the reference. Run the shared
`ARTIFACT_OUTPUT_CONFORMANCE_VECTORS` for output conformance.

## 5. PreparedAction authoring

A model-selectable `external_write` must declare `prepared_action`. The model calls the preparation
capability, which must be pure and read-only and returns an exact preview. The Host freezes it and executes
the host-only execution capability only after authorization, with idempotency and the declared receipt.
Never re-resolve targets at execution time; execute exactly what the preview froze.

The preview `arguments` are the re-executable call of the tool, not the provider's wire parameters:

* every key is a declared argument of the tool (a Trello `list_id`, never the API's `idList`);
* every required argument is present;
* every argument the caller supplied is echoed with the same value, an empty string included. Provider
  normalization may add subfields but never changes what was supplied.

A provider may fill an optional argument with its own default (for example today's date). Declare it in
`provider_default_arguments`: the host then accepts an unset or empty supplied value there and the filled
value in the preview. A non-empty supplied value stays strict, and the declaration must name an optional
declared input. Declare it in the manifest, which is signed, not in tool code.

`nutria_plugin.check_prepared_preview(capability, input_schema, requested, snapshot)` is the single
definition of this rule; call it in plugin tests with the schema your server exposes.
`PREVIEW_CONFORMANCE_VECTORS` are shared cases that plugin tests and hosts both run against their own
implementation.

Schema extension keys the host understands on a tool argument: `x-nutria-host-control` (the host
supplies the value, for example a state fingerprint). Anything else under `x-nutria-` is host-private.
A tool with a host-control argument must also return the matching fingerprint in its preview's
top-level `receipt`; see `reviewable-actions.md` and `assert_receipt_bindings`.

## 6. Hierarchical attribute operations

An entity can own child entities (variants of an item, ads of a campaign, establishments of an
organization, child resources of a configuration). The Agent decides **entity, children, attribute, value
and scope**; the provider materializes it. The contract is domain-neutral (`nutria_plugin.hierarchy`):

| Scope | Meaning |
| --- | --- |
| `self` | The value applies to the entity itself only. |
| `selected_children` | The value applies to exactly the listed children (`targets`). |
| `all_children` | The value applies to every relevant child. Any value a child held before, including a special one from an earlier operation, is replaced. |

* `overrides` are explicit exceptions of **this operation only** (`all_children` with other values for named
  children, e.g. creation "all at V, but B at X"). They are never remembered: a later `all_children`
  operation replaces them. Do not model durable inheritance.
* A capability declares what it supports per attribute with `hierarchical_attributes`
  (`[{"attribute": "...", "scopes": ["all_children", ...]}]`). Different attributes may declare different
  scopes. Only write capabilities may declare it; an attribute appears once.
* `apply_attribute_operation` is the reference semantics (the oracle for contract tests);
  `EffectiveAttributeState` is the canonical readback.
* **Readback is the effective state**, not the provider's physical layout. If the provider stores a value on
  the children and leaves the parent blank, report the effective values per child and put the physical
  parent value in `provider_representation` (observability only). The Agent must never need to know how the
  provider stores it.
* Facts stay facts: report per-child `TargetFact.effective_values` and, on the parent target,
  `provider_representation`. Completion is still concluded by the Host from the declared contract, and the
  Agent decides whether the Objective is complete.

## 7. Capability families

A capability family is a shared contract for a fixed consumer (a Host component, an automation or a
store rule) that must use any provider without knowing which one it is. Family data is packaged with
the SDK (`src/nutria_plugin/families/<root>.json`); the rule book is
[capability-families.md](capability-families.md).

A capability opts in with `implements`, for example:

```json
"domains": ["shipping.acme"],
"implements": ["shipping.shipment.create@1"]
```

`implements` is optional and additive. The SDK validates every entry when the manifest loads and
`check_family_conformance(capability)` returns stable violation codes for tests. A conforming
capability:

- has a domain below the family root (`shipping` or `shipping.<slug>`);
- matches the verb effect and, for effects, the family `completion_basis`;
- declares one input per required family field, by `semantic_field`, and one output per required
  field, by `output_name`, with the same `data_class`;
- for an artifact field, produces `resource_type: artifact` with an `artifact` spec that accepts the
  family media type.

Use `load_family(root, major)` to read the fields and `family_verb("<verb id>@<major>")` to obtain the
`conformance_vectors` your tests run against a fake provider. Do not add family-specific logic to the
SDK: a family is data, and shared domain logic belongs to a domain kit outside it.

The first family is `shipping@1`: tracking (with `delivered` and `incident`), create, cancel, the
label PDF and the optional carrier confirmation step.

## 8. Accounts and connection health tools

`manifest.accounts.mode` (`single` default, or `multiple`) tells the Host that an installation may
hold several provider accounts. It does not change the capability contract: the Host runs one plugin
process per account, so a capability always acts for the account of its process. Read the account with
`account_ref()`, its environment with `account_environment()` and write all local state under
`plugin_state_dir(default)`. Never switch accounts inside a process: the account comes from the runtime,
not from a model argument.

`manifest.health.tool` names the read-only tool the Host polls per account. It must be one of the
manifest's declared capability tools, so declare it as an ordinary read capability (model- or
host-exposed). The tool must be cheap, bounded, mutation-free, and must never retry a rejected login
aggressively. Return `connection_health(state, detail, human_action=..., facts=...)`: use
`reauthentication_required` when the provider rejects credentials, `unreachable` on a network failure
and `misconfigured` when required settings or secrets are missing. `detail` is shown to the model and
must never contain a secret. `health.interval_seconds` defaults to 900 and is bounded to 60–86400.

A UNIX server operator maps one provider account to one UNIX identity and reports the typed
`OperatorHealthFacts` (`profile_id`, `server_ref`, `host`, `user`, `layer`, `connection_mode`,
nullable `workspace_root`, `bound_fingerprint`, `structural_fingerprint` and `guarantees`); see
[unix-operator.md](unix-operator.md).

## 9. Validation errors

| Error | Fix |
| --- | --- |
| `non-read capabilities must declare completion explicitly` | Add `completion` (`declared` or `none`). |
| `read capabilities observe; they must not declare completion` | Remove `completion` from reads. |
| `external_write capabilities must have effect_scope 'world'` | Set `effect_scope: "world"`. |
| `agent_local capabilities cannot declare completion evidence` | Use `evidence: "none"` or another scope. |
| `model-selectable world writes require declared completion evidence` | Declare receipts and basis. |
| `model-selectable world writes require execution idempotency` | Add `idempotency.required_for_execution`. |
| `model-selectable external writes require prepared_action` | Add a `prepared_action` contract. |
| `declared completion evidence requires receipts` / `... a basis` | Fill both. |
| `completion evidence 'none' must not declare receipts or basis` | Remove them. |
| `completion receipts must be stable lowercase identifiers` | Use ids like `email.reply.sent`. |
| `model-selectable reads require declared outputs` | Declare `produces` with `data_class`. |
| `model-selectable writes require declared inputs` | Declare every business input with `data_class`. |
| `a confirmed mutation cannot come from a failed or inapplicable outcome` | Fix the reported facts. |
| `verified requires a mutation fact other than none` | Report the mutation you verified. |
| `partial operations must report at least two targets` | Report per-target outcomes. |
| `verified operations cannot report mismatched fields` | Report `verification: "mismatch"`. |
| `capability family conformance failed: missing_family_input:<field>` | Declare the required family input by `semantic_field`. |
| `capability family conformance failed: missing_family_output:<field>` | Declare one output per required family field, by `output_name`. |
| `capability family conformance failed: incompatible_family_input_data_class:<field>` | Use the family `data_class` (0.10 requires the same class). |
| `capability family conformance failed: family_domain_outside_root:<verb>` | Declare the family root or a subdomain of it. |
| `capability family conformance failed: unknown_family_verb:<verb>` | Check the verb id and major in `src/nutria_plugin/families/`. |
| `capability family conformance failed: family_completion_basis_mismatch:<verb>` | Match the family completion basis. |
| `health.tool ... must be a declared capability tool` | Declare a capability with that exact `capability.tool`. |
| `may declare recommended_permission only with effect 'write'` | Remove `recommended_permission` from `read` and `external_write` capabilities; it is write-only. |
| `must not recommend recommended_permission 'without_asking' with a prepared_action` | Use `ask`, or omit the recommendation: a prepared action has its own approval path. |
| `must not recommend recommended_permission 'without_asking_when_requested' with a prepared_action` | Use `ask`, or omit the recommendation: a prepared action has its own approval path. |
| `must not recommend recommended_permission 'without_asking' while bound as operator profile ...` | Use `ask`, or omit the recommendation: an operator binding has its own approval path. |
| `must not recommend recommended_permission 'without_asking_when_requested' while bound as operator profile ...` | Use `ask`, or omit the recommendation: an operator binding has its own approval path. |
