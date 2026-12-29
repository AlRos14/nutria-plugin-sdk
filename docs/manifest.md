# plugin.json manifest reference

`plugin.json` is the single source of truth for plugin identity, runtime,
capability authority, prepared-action provider defaults, provider topology,
accounts, connection health, task types, routines, and level-2 operator profiles. SDK 0.17.0 accepts
exactly schema `6.0`; older schemas and unknown fields fail validation.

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
`optional_secrets`, `remote_endpoints`, `tags`, `task_types`, `routines`, `reviewable_actions`,
`operator_profiles`, `admin_extensions`, `admin_flows`, `accounts`, `health`, `mcp_server_entry`,
`homepage`, `license`, and `signature`. A `compatibility` field is not part of schema 6.0.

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
- optional `recommended_permission`: `without_asking`, `without_asking_when_requested`, or
  `ask` (see below);
- optional `transmission`: a `TransmissionContract` declaring whether the capability is
  `local` or `mediated` along declared routes (see below);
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

### Recommended permission

A capability may declare `recommended_permission`: `"without_asking"`,
`"without_asking_when_requested"`, or `"ask"`. It is the plugin's **recommendation** for
whether the agent may act without asking a person, never a grant: the Host decides, and an
administrator may later override the recommendation per brand. When the field is absent (the
default is `None`, not stated), the Host treats the capability exactly as it did before this
field existed.

Recommend `"without_asking"` only for free internal work such as drafts and the plugin's own
records (for example saving a draft note the person can review or discard): the agent may act
without asking a person, also in scheduled or background work. Recommend
`"without_asking_when_requested"` for anything that spends money or provider quota: the agent
may act without asking, but only in a turn that answers a person's request. Recommend `"ask"`
for moving, renaming, deleting, approving, or anything a person would want to confirm before
it happens. Effects outside the company never use it: the field is allowed only on
`effect: "write"` capabilities, so any value on a `read` or an `external_write` capability is
rejected. Both without-asking values are also rejected when the capability declares a
`prepared_action` or is bound to a role of an operator profile, because both have their own
approval path; `"ask"` stays allowed there.

`model_dump(mode="json")` includes the field (`null` when not stated). Dumps that exclude
`None` values — `to_file`, and the signing payload in the Python API documentation — omit an
unstated field, so an unchanged manifest keeps the same canonical payload that way; a hash
computed over a plain dump without excluding `None` does gain the `null` field.

### Transmission contract

`src/nutria_plugin/transmissions.py::TransmissionContract` declares where a capability
sends or receives data. It is declaration data in the manifest, not a transport: the SDK
validates the declaration and performs no transmission itself. Declaring the boundary in
the capability contract means a reader does not have to infer it from provider or vendor
names, which the SDK never carries.

| Field | Contract |
|---|---|
| `transmission.mode` | `local` (no routes) or `mediated` (at least one route); required when `transmission` is present |
| `transmission.routes` | list of `TransmissionRoute`, default empty, at most `MAX_TRANSMISSION_ROUTES` (32); a `local` contract must have none, a `mediated` contract must have at least one |

Each route:

| Field | Contract |
|---|---|
| `transmission.routes.id` | stable lowercase slug, `^[a-z][a-z0-9_.-]{0,95}$` (at most 96 characters); unique within the contract |
| `transmission.routes.receiver` | same slug form; a symbolic receiver name, never a URL or address (no scheme, slash or `@`) |
| `transmission.routes.protocol` | `https`, `mcp`, `smtp`, `imap`, `ssh`, `cli` or `public_web` |
| `transmission.routes.phases` | non-empty list of `read`, `preview`, `execute` or `maintenance`; at most `MAX_TRANSMISSION_PHASES_PER_ROUTE` (4), no duplicates |
| `transmission.routes.fields` | list of `TransmissionField`, required in every route and at most `MAX_TRANSMISSION_FIELDS_PER_ROUTE` (128); an empty list explicitly declares that the route carries no declared fields |
| `transmission.routes.max_calls` | strict integer from 1 to 128, default 1; booleans, floats and strings are rejected |

Each field:

| Field | Contract |
|---|---|
| `name` | safe ASCII identifier, `^[A-Za-z_][A-Za-z0-9_.-]{0,127}$`; unique within its route |
| `source` | `argument`, `resource`, `artifact`, `state`, `setting`, `credential`, `constant`, `derived` or `response` |
| `required` | strict boolean, default `true`; numbers and strings are rejected |
| `binding` | optional identifier in the same syntax as `name`, including uppercase setting and credential names (for example an environment-variable key); a name only, never a value |

Unknown keys are rejected at every level, so no untyped extension data can ride along in
the declaration. Route ids, phases and field names must not repeat.

Phase and effect must agree, checked on the capability that carries the contract:

- a `read` capability must not declare a `preview` or `execute` transmission phase;
- a `write` or `external_write` capability must not declare a `read` transmission phase;
- a `preview` transmission phase requires the capability to declare a `prepared_action`
  or a `reviewable_action_id`.

Transmission field names are **not** checked against the capability `inputs`: inputs are
often incomplete while a manifest is being authored, and the transmission declaration
stands on its own. Existing effect, permission and completion rules are unchanged.

Omitting `transmission` means not stated: the capability is treated as legacy unknown,
not as `local`. As with `recommended_permission`, `model_dump(mode="json")` includes the
field (`null` when not stated), while dumps that exclude `None` values — `to_file` and
the signing payload — omit an unstated field, so an unchanged manifest keeps the same
canonical payload that way.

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
| `recommended_permission` on a `read` or `external_write` capability | `may declare recommended_permission only with effect 'write'` |
| `recommended_permission: without_asking` or `without_asking_when_requested` with a `prepared_action` | `must not recommend` / `its own approval path` |
| `recommended_permission: without_asking` or `without_asking_when_requested` on an operator-profile role capability | `while bound as operator profile` |
| model-exposed world write without declared evidence | `declared completion evidence` |
| model-exposed world write without required idempotency | `execution idempotency` |
| `declared` evidence without receipts or basis | `requires receipts` / `requires a basis` |
| `local` transmission with routes | `local transmission must not declare routes` |
| `mediated` transmission without routes | `mediated transmission requires at least one route` |
| repeated transmission route id, phase or field name | `must not repeat` / `must not contain duplicates` |
| `read` capability with a `preview` or `execute` transmission phase | `preview or execute phases` |
| `write`/`external_write` capability with a `read` transmission phase | `transmission read phase` |
| `preview` transmission phase without `prepared_action`/`reviewable_action_id` | `preview phase requires a prepared_action or reviewable_action_id` |
| input/output without `data_class`, or legacy `sensitivity` | `data_class` / `sensitivity` |
| skill frontmatter with `triggers` (or any unknown key) | `triggers` |
| reviewable action referencing unknown or mis-typed capabilities | existing reviewable errors |
| `health.tool` without a matching `capability.tool` | `must be a declared capability tool` |
| operator bulk path traversal or outside `workspace_root` | `OPERATOR_PROFILE_PATH_TRAVERSAL` / `OPERATOR_PROFILE_PATH_OUTSIDE_WORKSPACE_ROOT` |
| operator bulk paths without a `workspace_root` | `OPERATOR_PROFILE_PATH_OUTSIDE_WORKSPACE_ROOT` |
| operator relative or root `/` `workspace_root` | `OPERATOR_PROFILE_WORKSPACE_ROOT_INVALID` |
| operator layer window above the layer ceiling | `OPERATOR_PROFILE_INVALID_LAYER_WINDOW` |
| operator role naming a capability not in the manifest | `OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY` |
| operator layer config for an unsupported layer | `OPERATOR_PROFILE_LAYER_CONFIG_UNSUPPORTED` |
| duplicate task type id | `must not contain duplicate IDs` |
| task type id prefix not matching the declaring manifest id | `must use prefix` |
| task type covering an unknown or foreign capability | `unknown or foreign capability` |
| capability covered by more than one task type | `more than one task type` |
| skill covered by more than one task type | `more than one task type` |
| task type coverage listing neither a capability nor a skill | `at least one capability or skill` |
| repeated capability or skill in one coverage | `listed more than once` |
| covered skill missing from the plugin directory | `covers unknown skill` |
| empty `task_types` list | `task_types must not be empty` |
| task type label without `es` or `en` | `must include 'es' or 'en'` |
| task type `recommended_power` outside the three tiers | `recommended_power` |
| duplicate routine id | `routines must not contain duplicate IDs` |
| routine id prefix not matching the declaring manifest id | `must use prefix` |
| routine referencing a task type not declared in the manifest | `references task_type` |
| weekly schedule without `weekday` or `weekday` outside weekly | `weekday` |
| monthly schedule without `day_of_month` or `day_of_month` outside monthly | `day_of_month` |
| empty `routines` list | `routines must not be empty` |

Model-exposed `external_write` capabilities also declare `prepared_action`,
`idempotency` and `completion`. Reviewable delivery capabilities are instead
host-only and are linked through `reviewable_action_id`.

## Task types and power tiers

`manifest.task_types` is optional (default `None` = not stated). It lets a plugin declare the
kinds of work it does (its domains) so a client can pick a power tier per task type. A task type
covers the guides (skills) and tools (capabilities) in which the plugin wants that tier to do the
work. Entering a domain — loading one of its covered guides or calling one of its covered tools —
makes the Host discard lower-model work and restart on the domain's tier. A guide shared across
kinds of work must stay unmarked: covering it in one task type would move all work that loads it
into that domain. The plugin only **suggests** a tier; central approves it and the client chooses.
Reading `task_types` never authorizes a charge, and an unmarked capability, unmarked guide or
legacy plugin defaults to Habitual.

```json
"task_types": [
  {
    "id": "brand_studio.piece_with_product",
    "label": {"es": "Pieza con producto", "en": "Product piece"},
    "description": "Composition, creative direction, packaging check.",
    "recommended_power": "maxima",
    "covers": {
      "capabilities": ["brand_studio.image.place_product"],
      "skills": ["piece-with-product"]
    }
  },
  {
    "id": "brand_studio.brand_kit",
    "label": {"es": "Kit de marca", "en": "Brand kit"},
    "description": "Build a brand kit from the source documents.",
    "recommended_power": "alta",
    "covers": {"skills": ["brand-kit"]}
  }
]
```

| Field | Contract |
|---|---|
| `task_types[].id` | fully qualified `<plugin_id with "-" replaced by "_">.<slug>`, slug `^[a-z][a-z0-9_]{0,63}$`; the prefix must match the declaring manifest's `id`; unique in the manifest |
| `task_types[].label` | locale to text map, at least one entry, values 1–80 characters; `es` or `en` must be present |
| `task_types[].description` | 1–500 characters |
| `task_types[].recommended_power` | `habitual`, `alta` or `maxima` (`RecommendedPower`) |
| `task_types[].covers` | `TaskTypeCoverage` with `capabilities` and/or `skills`, at least one entry across the two; each capability is the `id` of a capability declared in this manifest; each skill matches `^[a-z][a-z0-9-]{0,63}$` |

`covers.capabilities` defaults to `[]` and `covers.skills` defaults to `[]`; at least one of the
two must be non-empty (`task type covers must list at least one capability or skill`), and neither
list may repeat an entry. Every covered capability must exist in the same manifest; a foreign or
unknown id is rejected naming it. A capability and a skill may each belong to at most one task
type of the manifest; covering either a second time is rejected naming both task types. Skills
live in files, so the manifest model checks only their name shape and uniqueness: the CLI
`validate` and `pack` commands (and `validate_plugin_dir`/`pack_plugin`) require every
`covers.skills` entry to exist as `skills/<name>/SKILL.md` in the plugin directory with
frontmatter `name` equal to the folder name, otherwise reporting
`task type <id> covers unknown skill <name>`. Task type ids must not repeat. An empty list is
rejected: omit `task_types` or use `null`. Unknown keys are rejected on both the descriptor and
its coverage.

Omitting `task_types` keeps the manifest's canonical signing payload unchanged, and an absent
`skills` list is omitted by dumps that exclude `None` or defaults (`to_file` and the documented
signing payload), so a 0.15.0-shaped manifest with capability-only coverage keeps a byte-identical
payload. `model_dump(mode="json")` includes `task_types` (`null` when not stated) and the default
empty `skills`. Upgrade the Host before installing packages with this field or `covers.skills`.

## Routines

`manifest.routines` is optional (default `None` = not stated). It declares recurring work born in
one of the plugin's domains (task types), for example the Monday report:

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

The brand enables a routine in its panel; the Host creates the task at the scheduled time with
`objective` as the task's objective. The plugin only declares the default schedule and default
enabled state.

| Field | Contract |
|---|---|
| `routines[].id` | fully qualified `<plugin_id with "-" replaced by "_">.<slug>`, slug `^[a-z][a-z0-9_]{0,63}$`; the prefix must match the declaring manifest's `id`; unique among routines |
| `routines[].task_type` | the `id` of a task type declared in this manifest |
| `routines[].label` | same rules as task type labels: locale to text map, at least one entry, values 1–80 characters, `es` or `en` present |
| `routines[].description` | 1–500 characters |
| `routines[].objective` | 1–1000 characters of plain text written by the plugin author, used verbatim as the task's objective; no templating or placeholders |
| `routines[].default_schedule` | `RoutineSchedule`: `cadence` is `daily`, `weekly` or `monthly`; `time` is 24-hour `HH:MM` in the brand's local time; `weekday` is `monday` through `sunday` and is required for `weekly` and forbidden otherwise; `day_of_month` is an integer 1–28 and is required for `monthly` and forbidden otherwise |
| `routines[].default_enabled` | strict boolean, default `false` |

An empty `routines` list is rejected: omit the field or use `null`. Unknown keys are rejected on
the routine and on the schedule. When `routines` is absent, dumps that exclude `None` values
(`to_file` and the documented signing payload) omit it, so manifests without routines keep their
canonical payload. Upgrade the Host before installing packages with this field.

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

## Operator profiles

`operator_profiles` is optional and validated by one generic mechanism
(`src/nutria_plugin/operator.py::check_operator_profiles`). A profile declares a generic
**UNIX server**, not paths, operations, applications or databases: optional `workspace_root`
(absolute non-root POSIX path or `null`), git-excluded `bulk_paths` inside that root, the
`layer2_services`, optional smoke checks, the independent `supported_layers` (`0..3`:
observe/work/services/administration — numbers are independent identity templates, never
cumulative) and per-layer `layer_configs` (systemd-style `cpu_quota`, `memory_max`, `tasks_max`
and entry window default/maximum; layers 0/1 at most 2 h, layer 2 at most 1 h, layer 3 at most
30 min). No website, git repository, SQL database or PHP installation is required. The role map
(`open`/`read`/`write`/`exec`/`close`/`rollback`/`reconcile`/`status`) names capability ids that
must exist in the same manifest; the layer's UNIX identity is the permission. A settings-bound
profile declares `settings_slots` (`workspace_root`, `site_urls`, `service`, `log_path`) and is
filled by `bind_operator_profile`.

```json
"operator_profiles": [{
  "id": "unix-server",
  "domain_ref": "external.unix",
  "transports": ["ssh", "ssm"],
  "workspace_root": null,
  "layer2_services": ["sshd", "cron"],
  "smoke_checks": [
    {"id": "home-status", "kind": "url_status", "url": "https://server.example/",
     "expected_codes": [200, 301, 302]}
  ],
  "supported_layers": [0, 1, 2, 3],
  "layer_configs": [
    {"layer": 1, "cpu_quota": "100%", "memory_max": "1G", "tasks_max": 512,
     "window_default_seconds": 3600, "window_max_seconds": 7200}
  ],
  "roles": {
    "open": "unix.session.open", "read": "unix.files.read", "write": "unix.files.write",
    "exec": "unix.shell.exec", "close": "unix.session.close",
    "rollback": "unix.session.rollback", "reconcile": "unix.server.status",
    "status": "unix.server.status"
  }
}]
```

`bulk_paths` are relative to `workspace_root` or absolute inside it; `.`/`..`, empty segments,
backslashes and absolute paths outside the root are rejected, and non-empty bulk paths require a
`workspace_root`. Utilities without a workspace use shell/files as their UNIX identity and make
no global changes. A role capability offered to `public_customer` is rejected: level 2 is
internal-only.

`OperatorProfile.fingerprint()` is the stable hash the Host stores in a grant.
`structural_fingerprint()` ignores declared settings values; `bound_fingerprint()` includes the
bound values. `OperatorEntry` records the requested `server_ref`, `profile_id`, `layer`,
`justification` and optional `window_seconds` plus Host-frozen `host`, `bound_fingerprint`,
`expires_at` and optional `workspace_root`/`domain_ref`. `OperatorHealthFacts` reports one
provider account per UNIX identity with `profile_id`, `server_ref`, `host`, `user`, `layer`,
`connection_mode` (`existing`/`managed`), nullable `workspace_root`, `bound_fingerprint`,
`structural_fingerprint` and `guarantees`. See [unix-operator.md](unix-operator.md) for the
complete contract, settings binding, duration, session facts and conformance vectors.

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

A transmission credential binding must name one of the package secrets. The Host selects the authorized account and resolves the credential before transmission.
