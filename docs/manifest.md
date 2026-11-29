# plugin.json manifest reference

`plugin.json` is the single source of truth for plugin identity, runtime,
capability authority, prepared-action provider defaults, provider topology,
accounts, and connection health. SDK 0.11.0 accepts exactly schema
`6.0`; older schemas and unknown fields fail validation.

## Required top-level fields

| Field | Contract |
|---|---|
| `schema_version` | Literal `"6.0"` |
| `id` | Lowercase plugin slug |
| `name`, `description`, `author` | Non-empty display metadata |
| `version` | Semantic version |
| `runtime_types` | One or more supported runtime types |
| `capabilities` | At least one typed capability |
| `world_providers` | At least one typed provider |

Optional fields include `default_scope`, `paths`, `required_secrets`,
`optional_secrets`, `remote_endpoints`, `tags`, `reviewable_actions`,
`admin_extensions`, `admin_flows`, `accounts`, `health`, `mcp_server_entry`, `homepage`, `license`,
and `signature`. A `compatibility` field is not part of schema 6.0.

## Capability descriptor

Each capability declares:

- stable `id`, `title`, and `description`;
- `domains`: a closed business root (`products`, `orders`, `shipping`, `messaging`, `tasks`,
  `content`, `erp`, `external`) or a provider subdomain `<root>.<slug>`; the 0.9 ids `whatsapp`,
  `email`, `mrw`, `trello` remain valid as deprecated aliases, kept as declared;
- optional `implements`: family verbs as `<verb id>@<major>`, validated against the packaged family
  data (see [capability-families.md](capability-families.md));
- `effect`: `read`, `write`, or `external_write` (the authority/mutation dimension);
- `effect_scope`: `agent_local`, `internal_state`, `lifecycle`, or `world` (where the effect lands);
- concrete `tool` and optional `connection_id`;
- typed `inputs`, `consumes`, and `produces` bindings, each carrying a `data_class`;
- required `requirements.authority` and `requirements.audience`, plus resolved
  `requirements.task_context` (`required`, `optional`, or `forbidden`, default
  `optional`);
- required `exposure`: `model`, `host`, or `admin`;
- for every non-read capability, an explicit `completion` contract.

`host` and `admin` exposure require `non_callable_reason` with a stable code and
safe summary. `model` exposure must not declare it. Hosts structurally promote
task-owned resource bindings to effective `task_context: "required"`.

Provider-named `ResourceType` members (`email_*`, `whatsapp_*`, `trello_*`,
`mrw_*`) are deprecated since 0.10. They remain accepted unchanged until 1.0 and
emit no warning; new plugins declare namespaced resource types in
`world_providers`.

### Effect and effect scope

`effect` says how much authority a call needs. `effect_scope` is orthogonal and says
where the effect lands:

| `effect_scope` | Examples |
|---|---|
| `agent_local` | terminal, scratch files |
| `internal_state` | notebook, memory, preferences |
| `lifecycle` | Interactions, Tasks, PreparedAction storage |
| `world` | WooCommerce, MRW, Trello, email, WhatsApp |

`effect_scope: world` does **not** mean only world effects can complete an Objective.
"Remember this" legitimately completes through `internal_state`. A completion
expectation never exists merely because `effect != read`: it exists only when the
capability declares completion evidence.

### Completion contract

Every non-read capability declares exactly one of:

```json
"completion": {"evidence": "none"}
```

or

```json
"completion": {
  "evidence": "declared",
  "receipts": ["email.sent"],
  "basis": "delivery_confirmation",
  "targets": "single"
}
```

`basis` is one of `provider_outcome`, `confirmed_mutation`, `verified_readback`,
`delivery_confirmation` (two-phase: acceptance is not delivery), or `prepared_action`.
`targets: all_requested` means a multi-target effect is complete only when every
requested target is confirmed; a partial result stays `partial`. Read capabilities must
not declare completion. Hosts never synthesize receipts for writes.

Handlers report facts under `operation_facts` (see `OperationFacts`); they do not conclude
`completed`. `validate_capability_result` checks that reported facts can satisfy the
declared contract (declared receipts present on a confirmed mutation, basis respected,
no receipts when evidence is `none`).

### Data classification

Every input and output binding declares `data_class`:

| `data_class` | Meaning |
|---|---|
| `non_personal` | public or non-personal content |
| `business_resource_identifier` | product, order, SKU, EAN style identifiers |
| `operational_identifier` | internal operational refs (tracking, ids with no person) |
| `personal_identifier` | name, phone, email, address of a person |
| `personal_content` | free text that may contain personal data |
| `special_category` | health, biometric, and other special categories |

The contract declares the class; hosts must not infer it from field names. `semantic_field`
continues to carry semantic identity. `requires_provenance` stays independent.

### Validation rules enforced by the SDK

| Rule | Error contains |
|---|---|
| non-read capability without `completion` | `must declare completion explicitly` |
| read capability with `completion` | `must not declare completion` |
| `external_write` outside `effect_scope: world` | `effect_scope 'world'` |
| `agent_local` with declared completion evidence | `agent_local` |
| model-exposed `external_write` without `prepared_action` | `require prepared_action` |
| model-exposed world write without declared evidence | `declared completion evidence` |
| model-exposed world write without required idempotency | `execution idempotency` |
| `declared` evidence without receipts or basis | `requires receipts` / `requires a basis` |
| input/output without `data_class`, or legacy `sensitivity` | `data_class` / `sensitivity` |
| skill frontmatter with `triggers` (or any unknown key) | `triggers` |
| reviewable action referencing unknown or mis-typed capabilities | existing reviewable errors |
| `health.tool` without a matching `capability.tool` | `must be a declared capability tool` |

Model-exposed `external_write` capabilities also declare `prepared_action`,
`idempotency` and `completion`. Reviewable delivery capabilities are instead
host-only and are linked through `reviewable_action_id`.

## World provider descriptor

Every provider declares a stable ID, title, description, optional connection
and health capability, and one or more resource types. Each resource type has:

- a stable built-in or plugin-namespaced `id`;
- one or more `identity_fields`;
- optional search/inspect capability references;
- optional version field, TTL, and named safe/authorized projections.

Capability connections must have a matching provider connection. Referenced
search, inspect, health, prepare, and execute capabilities must exist in the
same manifest.

## Artifact bindings

A `kind: resource` input with `resource_type: artifact` is a plain World reference unless it declares
`input.artifact`. With it, file bytes travel: an `ArtifactSpec` with a non-empty `media_types` list, `max_bytes` between 1 and
`MAX_ARTIFACT_BYTES` (25 MiB), and `delivery: inline_base64`. `media_types` accepts exact MIME types
such as `application/pdf` or major wildcards such as `image/*`. A spec on any other input fails
validation.

`input.many: true` turns the input into a list of files (email attachments); it is allowed only on an
`artifact` input that declares the spec. The agent supplies a list of World artifact references, the
Host delivers a list of the same wire objects, and a prepared action freezes a list of descriptors.
The spec's optional `max_items` (1 through 20, default 10) bounds the list and `max_total_bytes`
(at most `MAX_ARTIFACT_BYTES * max_items`; `None` means only the per-file `max_bytes`) bounds the
decoded total.

The model supplies only an artifact reference. The Host resolves it in the authorized turn and gives
the plugin `{artifact_ref, sha256, media_type, byte_size, name, content_base64}` at preview and
execution. Prepared action arguments store the same descriptor without `content_base64`. Preview
conformance compares descriptors (element-wise for a list) and rejects content in frozen arguments.
Plugins call `read_artifact_arguments(values, spec)` for a list-valued input; it reports
`ARTIFACT_TOO_MANY` and `ARTIFACT_TOTAL_TOO_LARGE` in addition to the per-file codes.

An output with `resource_type: artifact` and `output.artifact` (the same `ArtifactSpec`) contains
`{name, media_type, byte_size, sha256, content_base64}`; `many: true` contains a list. The result
validator strictly decodes base64 and checks media type, maximum size, byte size and SHA-256. Without
`output.artifact` an artifact output is a plain reference and carries no bytes.

## Reviewable actions

The host owns the encrypted draft and approval lifecycle. A reviewable action
maps stable semantic fields to one host-only external-write capability. Every
delivery maps `recipient`, `body`, and `idempotency_key`; required capability
inputs must be mapped. The optional `attachments` semantic field maps to a
delivery argument that must be a list-valued artifact input (`many: true` with
an `artifact` specification); the host draft stores World artifact references,
approval shows each file's name, size and short SHA-256, and delivery resolves
and freezes the descriptors. Preparation capabilities produce `prepared_action`
and declare their actual `read` or `write` mutation scope. See
[reviewable-actions.md](reviewable-actions.md).

## Paths and settings

All component paths are relative and cannot contain empty, `.` or `..`
segments. `settings.schema.json` may use the host extensions
`x-nutria-store-scoped` and `x-nutria-store-default-key` for values that truly
vary by store.

## Accounts

`accounts` declares whether one plugin installation may serve several provider
accounts:

```json
"accounts": {"mode": "multiple"}
```

| Field | Contract |
|---|---|
| `accounts.mode` | `single` (default) or `multiple`; absent `accounts` means `single` |

The manifest never lists accounts or their secrets. Either mode runs one plugin
process per account. The Host passes `NUTRIA_ACCOUNT_REF`,
`NUTRIA_ACCOUNT_ENVIRONMENT` (`production` or `sandbox`) and
`NUTRIA_PLUGIN_STATE_DIR` to each process. Plugins read them through
`account_ref()`, `account_environment()` and `plugin_state_dir(default)` in
`src/nutria_plugin/runtime.py`; all local state belongs under
`plugin_state_dir`.

## Connection health

`health` declares the read-only tool the Host polls per account:

```json
"health": {"tool": "check_connection", "interval_seconds": 900}
```

| Field | Contract |
|---|---|
| `health.tool` | exact MCP tool name; must name one of the manifest's declared capability tools |
| `health.interval_seconds` | integer from 60 to 86400, default 900 |

The tool is read-only, cheap and performs no mutation. It returns a
`ConnectionHealth` object:

| Field | Contract |
|---|---|
| `state` | `ok`, `degraded`, `reauthentication_required`, `unreachable` or `misconfigured` |
| `checked_at` | timezone-aware datetime, ISO-8601 string on the wire |
| `detail` | model-safe text, at most 500 characters; never a secret |
| `human_action` | at most 500 characters, or `null` |
| `facts` | flat provider facts, at most 32 keys; scalar values only, no secrets |

`connection_health(state, detail, *, human_action=None, facts=None)` builds the
wire object and `parse_connection_health(value)` validates it. Malformed input
raises `ConnectionHealthError` with code `CONNECTION_HEALTH_MALFORMED`.
`reauthentication_required` means the provider rejected the credentials,
`unreachable` a network failure and `misconfigured` missing settings or
secrets. Never retry a rejected login aggressively: provider accounts lock out.

## Secrets and endpoints

Secret arrays contain names only. Remote endpoints must be absolute HTTP(S)
URLs and cannot target localhost, loopback, link-local, private, or reserved IP
ranges.

## Validation

```bash
uv run nutria-plugin validate .
uv run nutria-plugin pack . --output dist/plugin.zip
```
