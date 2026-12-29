# Plugin authoring guide

**Last verified against SDK 0.17.0** (manifest schema `6.0`).

This is the entry point for a fresh session that has to build or update a Nutria plugin. Read it top to
bottom once, then your brief in [briefs/](briefs/). The existing plugins are listed in
[plugins-inventory.md](plugins-inventory.md).

## How to read citations

| Citation | Repository |
|---|---|
| `src/nutria_plugin/…`, `docs/…`, `tests/…` (no prefix) | this SDK; checked by `tests/test_authoring_guide_drift.py` |
| `Host:path` | ChatBotNutralia (`/home/alejandro/Proyectos/ChatBotNutralia`), read-only for plugin work |
| `MRW:path` | `mrw-shipping-plugin` at 0.8.9-beta, tag `v0.8.9-beta`; `main` is the source branch |
| `plugin:path` | a file inside your own plugin repository |

`Host:` and `MRW:` citations are **not** checked by any test. They were re-read on 2026-11-28. Re-open the file
before relying on a detail.

When this guide and another document disagree, the code wins. Known disagreements are listed in
[section 15](#15-documents-that-disagree-with-the-code).

## 1. What a plugin is

(`Host:docs/adr/0001-agent-world-host-provider.md`, `Host:docs/adr/0018-host-check-budget.md`,
`Host:AGENTS.md` "Agent / Host Boundary")

| Role | Owns | Does not |
|---|---|---|
| Agent | language, intent, meaning, capability choice, whether a goal is done | execute effects outside the contract |
| Host | identity, authority, exact bindings, approval, prepared actions, idempotency keys, receipt classification | interpret prose, name vendors, contain plugin-specific code |
| Plugin (provider) | authoritative reads, pure previews, exact execution, facts about what the provider did | decide intent, approve, say "completed", keep drafts |
| SDK | the contracts both sides share | run anything |

A plugin is a ZIP: a manifest (`plugin.json`), connections, optional MCP server code, skills, context
documents, settings schema and admin assets. The Host loads the manifest, starts the packaged server and
projects its tools to agents. If your plugin needs the Host to learn something about your vendor, the
design is wrong: express it in the contract, or change the SDK first and the Host second
(`Host:docs/PLUGIN_WORLD_PROVIDERS.md`).

## 2. Repository layout and manifest

### 2.1 Layout

Follow `MRW:` (the most recent plugin). `nutria-plugin new <id>` creates a starting scaffold
(`src/nutria_plugin/packaging.py::scaffold_plugin`); it declares `declarative_api` and ships no
connection file, so for an MCP plugin change `runtime_types` and add the files below.

| Path | Content | In the ZIP |
|---|---|---|
| `plugin:plugin.json` | manifest | yes |
| `plugin:connections/<id>.json` | one connection | yes |
| `plugin:mcp_server/server.py` | stdio MCP server, `.py` files only | yes |
| `plugin:skills/<name>/SKILL.md` | domain guidance | yes |
| `plugin:context_docs/*.md` | domain documents | yes |
| `plugin:settings.schema.json` | non-secret settings (root `type: object`) | yes |
| `plugin:hooks/hooks.json` | `{"hooks": []}` unless needed | yes |
| `plugin:assets/` | images and declared admin JSON | yes |
| `plugin:README.md`, `plugin:CHANGELOG.md`, `LICENSE` | | yes |
| `plugin:tests/`, `plugin:docs/`, `.github/` | developer only | no |
| `plugin:pyproject.toml`, `plugin:uv.lock` | developer only | no |

**The Host is stricter than the SDK** (`Host:src/personas/plugins/bundle.py`):

- The only root files accepted are `plugin.json`, `README.*`, `LICENSE*`, `CHANGELOG*` and the settings
  schema. The SDK packs any other allowed-extension root file (for example `AGENTS.md` or a
  `shipping-source.json`) and the Host then rejects the ZIP with `Unexpected root file`. Keep such files
  under `plugin:docs/` or remove them before packing.
- `specs/` accepts json/yaml/xml/wsdl; `assets/` accepts images plus declared admin schemas;
  `mcp_server/` accepts `.py` only and only for `remote_mcp` plugins; `context_docs/` accepts `.md` only.
- Skill directory name must equal the skill `name`. Capability IDs a skill requires from your own
  namespace (the first id segment) must be ones your manifest exposes to the model; for a model-exposed `external_write` the ID to require is
  `<capability id>.prepare`.

### 2.2 Manifest top level

`src/nutria_plugin/manifest.py::PluginManifest`. Unknown fields are rejected.

| Field | Notes |
|---|---|
| `manifest.schema_version` | literal `"6.0"` |
| `manifest.id` | `^[a-z][a-z0-9\-]*$`, max 64 |
| `manifest.name`, `manifest.description`, `manifest.author` | required text |
| `manifest.version` | semantic version, e.g. `0.1.0` or `0.1.0-beta` |
| `manifest.runtime_types` | `remote_mcp`, `declarative_api`, `openapi_bridge`, `soap_bridge` |
| `manifest.default_scope` | `platform`, `store` (default), `persona` |
| `manifest.accounts` | one process per account and the local state directory, section 3.4 |
| `manifest.health` | per-account connection health tool, section 3.5 |
| `manifest.paths` | override component directories; leave the defaults |
| `manifest.required_secrets`, `manifest.optional_secrets` | secret **names** only |
| `manifest.remote_endpoints` | absolute http(s) URLs; private/loopback IP literals rejected |
| `manifest.capabilities` | at least one, section 4 |
| `manifest.world_providers` | at least one, section 4.6 |
| `manifest.tags` | free strings |
| `manifest.task_types` | optional kinds of work with recommended power tiers, section 4.9 |
| `manifest.routines` | optional recurring work born in one of the plugin's domains, section 4.10 |
| `manifest.reviewable_actions` | customer-message style delivery, section 5.7 |
| `manifest.operator_profiles` | independent UNIX server profiles, layers and roles, section 4.8 |
| `manifest.admin_extensions`, `manifest.admin_flows` | section 9 |
| `manifest.mcp_server_entry` | informational; the Host launches the file named by the connection endpoint |
| `manifest.homepage`, `manifest.license` | optional |
| `manifest.signature` | written by signing, section 11 |

### 2.3 A complete minimal manifest (read + effect)

This block is validated by the drift test, so it stays valid for the current SDK.

<!-- validate: manifest -->
```json
{
  "schema_version": "6.0",
  "id": "acme-notes",
  "name": "Acme Notes",
  "version": "0.1.0",
  "description": "Reads and creates notes in Acme.",
  "author": "Nutria",
  "runtime_types": ["remote_mcp"],
  "mcp_server_entry": "server.py",
  "required_secrets": ["ACME_API_KEY"],
  "remote_endpoints": ["https://api.acme.example"],
  "capabilities": [
    {
      "id": "acme.notes.read",
      "title": "Read one note",
      "description": "Read one note by its Acme identifier.",
      "domains": ["external"],
      "effect": "read",
      "effect_scope": "world",
      "tool": "get_note",
      "connection_id": "acme",
      "requirements": {"authority": "read", "audience": ["private_internal", "team_internal"]},
      "exposure": "model",
      "inputs": [
        {"kind": "value", "semantic_field": "note_id", "argument_name": "note_id", "required": true,
         "data_class": "operational_identifier", "accepted_origins": ["current_user", "world_resource"]}
      ],
      "produces": [
        {"result_path": ".note", "resource_type": "acme.note", "output_name": "note",
         "data_class": "personal_content"}
      ]
    },
    {
      "id": "acme.notes.create",
      "title": "Create a note",
      "description": "Preview one note, then create it exactly once after authorization.",
      "domains": ["external"],
      "effect": "external_write",
      "effect_scope": "world",
      "tool": "create_note",
      "connection_id": "acme",
      "requirements": {"authority": "write_external", "audience": ["private_internal", "team_internal"]},
      "exposure": "model",
      "prepared_action": {"preview_argument": "preview_only", "preview_value": true,
                          "execute_value": false, "ttl_seconds": 900},
      "idempotency": {"argument_name": "idempotency_key", "required_for_execution": true},
      "completion": {"evidence": "declared", "receipts": ["acme.note.created"],
                     "basis": "confirmed_mutation", "targets": "single"},
      "inputs": [
        {"kind": "value", "semantic_field": "text", "argument_name": "text", "required": true,
         "data_class": "personal_content", "accepted_origins": ["current_user", "world_resource"]}
      ],
      "produces": [
        {"result_path": ".note", "resource_type": "acme.note", "output_name": "note",
         "data_class": "personal_content"}
      ]
    }
  ],
  "world_providers": [
    {
      "id": "acme",
      "title": "Acme",
      "description": "Authoritative Acme notes.",
      "connection_id": "acme",
      "resource_types": [
        {"id": "acme.note", "title": "Note", "description": "One Acme note.",
         "identity_fields": ["id"], "inspect_capability": "acme.notes.read"}
      ]
    }
  ]
}
```

## 3. Connections, secrets and settings

### 3.1 Connection files

The **Host** model is the one that counts: `Host:src/personas/skills/connections.py` (`SkillConnection`,
unknown keys rejected). The SDK does not validate connection files.

MCP plugin (what MRW, email, WhatsApp and Trello use, `MRW:connections/mrw.json`):

```json
{
  "id": "acme",
  "type": "mcp",
  "name": "Acme",
  "description": "Acme notes through the packaged MCP server.",
  "endpoint": "stdio://server.py",
  "auth": {"type": "none"},
  "tools": []
}
```

| Fact | Detail |
|---|---|
| `id` | `^[a-z][a-z0-9\-]*$` (no underscores). It must equal the `connection_id` in the manifest and is global across plugins: pick a vendor-specific id |
| `type` | `mcp`, `api`, `soap` |
| `endpoint` | `stdio://<file in mcp_server/>` for packaged servers; an http(s) URL for an already running MCP server |
| Tool names seen by agents | `conn_<connection id>__<tool>` (`Host:src/personas/skills/connections.py` `parse_connection_tool_name`) |
| `timeout_seconds` | default 30; a stdio tool call is cut at four times this value (`Host:src/ai/tools/mcp/stdio_client.py`) |
| `auth.type` (non-stdio) | `none`, `api_key`, `bearer`, `basic`, `woo_mcp`, `custom_header`, with `env_var` style keys |

Non-MCP runtimes: for `openapi_bridge` and `soap_bridge` the Host generates connections from `specs/`
(`Host:src/personas/plugins/openapi_bridge.py`, `Host:src/personas/plugins/soap_bridge.py`); the
generated id is `<plugin dir>--<spec stem>`. No production plugin uses them. **Build an MCP plugin
unless the brief says otherwise**: only your own code can produce previews, fingerprints and facts.

### 3.2 Secrets and settings

(`Host:src/personas/plugins/runtime_env.py`, `Host:src/personas/plugins/secret_cache.py`)

- The server is launched as a subprocess with the Host's Python. Each declared secret arrives as an
  environment variable with the same name. Values are stored encrypted by the Host (admin API, secrets
  endpoint in `Host:src/api/routers/admin_plugins.py`), with the Host environment as fallback.
- A missing `required_secrets` value forces the plugin disabled at install and blocks enabling.
- Non-secret settings arrive as one JSON string in `NUTRIA_PLUGIN_SETTINGS_JSON`
  (schema: `plugin:settings.schema.json`; extension keys `x-nutria-store-scoped`,
  `x-nutria-store-default-key`, see `docs/manifest.md`).
- Logs go under `NUTRIA_PLUGIN_LOG_DIR`. Local state goes under `plugin_state_dir(...)`: the Host's
  `NUTRIA_PLUGIN_STATE_DIR` when it provides one, otherwise the plugin's own default (for example
  `plugin:mcp_server/.state/`, a hidden path that survives a reinstall with replace). Section 3.4.
- The subprocess inherits the whole Host environment. Read only your declared names. Do not import Host
  modules.
- Secret names are global as environment fallbacks: prefix them with the vendor (`ACME_API_KEY`).
- Never put a secret value in the manifest, a connection, a skill, a fixture, a log line, an error
  string or a tool result (`docs/security.md`).

### 3.3 Dependencies

The ZIP installs nothing. Imports must resolve in the Host environment (`Host:pyproject.toml` lists
`httpx`, `lxml`, `pydantic`, `mcp`, `pyyaml`, `requests`, `cryptography` and `nutria-plugin`; it does not
list `zeep`). A new dependency is a Host change and needs the owner.

### 3.4 Accounts and per-account state

A plugin that can serve several provider accounts (mailboxes, phone numbers, store connections) declares
it:

```json
"accounts": {"mode": "multiple"}
```

`accounts.mode` is `single` (default, today's behaviour) or `multiple`; `accounts` itself is optional, and
an absent field means `single`. Either mode starts the same runtime: **the Host runs one plugin process
per account**. The mode only tells the Host that the installation may hold more than one account.

Every process receives these variables (`src/nutria_plugin/runtime.py`):

| Variable | Meaning |
|---|---|
| `NUTRIA_ACCOUNT_REF` | the Host account reference; absent when the Host runs the plugin outside its account table |
| `NUTRIA_ACCOUNT_ENVIRONMENT` | `production` or `sandbox`; absent means `production` |
| `NUTRIA_PLUGIN_STATE_DIR` | the private directory this process may write to |

Read them with `account_ref()`, `account_environment()` and `plugin_state_dir(default)`, not with
`os.environ` directly:

- `account_ref()` returns the reference, or `None` when the process is not account-scoped.
- `account_environment()` returns `production` when unset and raises `ValueError` for any value other than
  `production` or `sandbox`. Never guess that an unknown environment is production.
- All local state lives under `plugin_state_dir(...)`: SQLite databases, caches, the idempotency ledger,
  downloaded media and lock files. Two accounts never share a directory, so never derive state from the
  installed package, the process working directory or a fixed `plugin:mcp_server/.state/` when the Host
  provides the variable.
- `plugin_state_dir()` creates the directory when missing and returns `NUTRIA_PLUGIN_STATE_DIR` whenever it
  is set to a non-empty value, even if a default was passed.
- `default=` is only for a single-account plugin run outside a multi-account Host: pass the directory the
  plugin used before 0.10 (`plugin:mcp_server/.state/`). With no variable and no default the helper raises
  a runtime error rather than writing somewhere inside the installed package.
- Secrets still arrive as the names declared in `required_secrets`/`optional_secrets`, one account's values
  per process. Never write a secret value into the state directory.

### 3.5 Connection health

A plugin whose connection can stop working declares one health tool
(`src/nutria_plugin/health.py::HealthSpec`):

```json
"health": {"tool": "check_connection", "interval_seconds": 900}
```

| Field | Contract |
|---|---|
| `health.tool` | exact MCP tool name, the same pattern as a capability tool; it must name one of the manifest's declared capability tools, and that capability must be `effect: read` (the Host calls it on its own schedule, without a turn or an approval) |
| `health.interval_seconds` | integer from 60 to 86400, default 900; the Host polls no faster |

`health` is optional; without it the Host has no per-account health check (today's behaviour). The tool
must be read-only, cheap, bounded by its own timeout and free of mutations. It is not a login flow: never
retry rejected credentials aggressively, because repeated failed logins lock provider accounts.

Return the shared wire object built by `connection_health(...)`:

```json
{
  "state": "reauthentication_required",
  "checked_at": "2026-11-29T10:00:00Z",
  "detail": "The provider rejected the stored credential.",
  "human_action": "Sign in again and update the plugin secret.",
  "facts": {"account": "sales@example.test", "provider_status": 401}
}
```

| Field | Contract |
|---|---|
| `state` | `ok`, `degraded`, `reauthentication_required`, `unreachable` or `misconfigured` |
| `checked_at` | timezone-aware datetime, an ISO-8601 string on the wire; the helper sets it to now UTC |
| `detail` | model-safe text, at most 500 characters. Never put a secret, token, password, full header or unnecessary personal data here: the Host may show it to the model |
| `human_action` | at most 500 characters: what a person must do, or `null` when nobody has to act |
| `facts` | flat provider facts, at most 32 keys, scalar values only except `guarantees` (up to 64 distinct printable string labels, 1–200 characters). Keep objects and secrets out |

| Situation | `state` |
|---|---|
| The connection answers and works | `ok` |
| It works with a limitation worth showing (rate limit, stale cache, expiring token) | `degraded` |
| The provider rejects the credentials | `reauthentication_required` |
| DNS, connection, timeout or endpoint failure | `unreachable` |
| A required setting or secret is missing | `misconfigured` |

`connection_health(state, detail, *, human_action=None, facts=None)` builds the object with
`checked_at` set to now UTC. `parse_connection_health(value)` validates an object (a decoded mapping or
its JSON object text) and raises `ConnectionHealthError` with stable code
`CONNECTION_HEALTH_MALFORMED`; the message names the invalid fields and never echoes their values.
Health is a fact, not an authorization: the Host does not block a capability because the last check
failed.

## 4. Capabilities

`src/nutria_plugin/capabilities.py::CapabilityDescriptor`. Full authoring rules:
`docs/capability-authoring.md`.

### 4.1 Fields

| Field | Notes |
|---|---|
| `capability.id` | stable dotted id, `<vendor>.<resource>.<verb>` |
| `capability.title`, `capability.description` | what it does, in business terms |
| `capability.domains` | a closed business root (`products`, `orders`, `shipping`, `messaging`, `tasks`, `content`, `erp`, `external`) or a provider subdomain `<root>.<slug>` (`shipping.mrw`). The 0.9 ids `whatsapp`, `email`, `mrw`, `trello` stay valid as deprecated aliases, kept exactly as declared (`src/nutria_plugin/domains.py`). A new root is an SDK release plus a Host upgrade |
| `capability.implements` | optional family verbs as `<verb id>@<major>`, for example `shipping.shipment.create@1`; validated against the packaged family data (`src/nutria_plugin/families`) |
| `capability.effect` | `read`, `write`, `external_write` |
| `capability.effect_scope` | `agent_local`, `internal_state`, `lifecycle`, `world` |
| `capability.tool` | exact MCP tool name |
| `capability.connection_id` | connection id; needs a world provider with the same one |
| `capability.consumes` | resource interfaces consumed (`name`, `resource_type`) |
| `capability.produces` | outputs: `result_path`, `resource_type`, `output_name`, `many`, `data_class` |
| `capability.inputs` | section 4.3 |
| `capability.requirements` | `authority` (`read`, `write_internal`, `write_external`), `audience`, `task_context` (`optional` default, `required`, `forbidden`) |
| `capability.exposure` | `model`, `host`, `admin` |
| `capability.non_callable_reason` | required for `host`/`admin`, forbidden for `model`: `code`, `safe_summary` |
| `capability.prepared_action` | `preview_argument`, `preview_value`, `execute_value`, `ttl_seconds` (60–86400) |
| `capability.idempotency` | `argument_name`, `required_for_execution` |
| `capability.provider_default_arguments` | optional inputs the provider fills itself |
| `capability.completion` | `evidence`, `receipts`, `basis`, `targets` |
| `capability.hierarchical_attributes` | parent/children writes: `attribute`, `scopes` (`self`, `selected_children`, `all_children`) |
| `capability.reviewable_action_id` | only on the delivery capability of a reviewable action |
| `capability.recommended_permission` | optional recommendation (`without_asking`, `without_asking_when_requested`, or `ask`; `RecommendedPermission`); only on `effect: write`, never a grant — the Host decides, section 4.2 |
| `capability.transmission` | optional `TransmissionContract`: `local` or `mediated` along declared routes (`TransmissionRoute`, `TransmissionField`); omitted means legacy unknown, not `local`, section 4.2.1 |

### 4.2 Read or effect

| You are doing | Declare |
|---|---|
| Observing the vendor | `effect: read`, `effect_scope: world`, no `completion`, `produces` required if model-exposed |
| Changing only plugin-local records (labels, filters) | `effect: write`, `effect_scope: internal_state`, `completion` |
| Changing the vendor or reaching a person | `effect: external_write`, `effect_scope: world`, and when model-exposed: `prepared_action` + `idempotency.required_for_execution` + `completion.evidence: declared` |
| Irreversible/maintenance operation no agent should choose | `exposure: host` or `admin` with `non_callable_reason`; check that something can actually invoke it (reviewable action or admin flow) |

`completion.basis` values: `provider_outcome` (the provider's own success is the terminal fact),
`confirmed_mutation`, `verified_readback` (you read the target back and compared), 
`delivery_confirmation` (acceptance is not delivery), `prepared_action` (a preview or preparation).
`completion.targets: all_requested` means one success out of ten is not completion. Choose the strongest
basis your provider can really satisfy, never a stronger one.

On a `write` capability you may also declare `capability.recommended_permission`: the plugin's
recommendation (`without_asking`, `without_asking_when_requested`, or `ask`, type
`RecommendedPermission`) for whether the agent may act without asking a person. It is never a
grant: the Host decides, and an administrator will later be able to override it per brand. Omit
it and the Host treats the capability as before. Recommend `without_asking` only for free
internal work such as drafts and the plugin's own records: the agent may act without asking,
also in scheduled or background work. Recommend `without_asking_when_requested` for anything
that spends money or provider quota: the agent may act without asking, but only in a turn that
answers a person's request. Recommend `ask` for moving, renaming, deleting, approving, or
anything a person would want to confirm. Effects outside the company never use it: any value
on `read` or `external_write` is rejected, and both without-asking values are rejected with a
`prepared_action` or an operator-profile role binding, which have their own approval path.

### 4.2.1 Transmission contracts

`src/nutria_plugin/transmissions.py::TransmissionContract`. A capability may declare where
its data goes by declaring a transmission contract instead of leaving the boundary to be
inferred from provider names. The SDK validates the declaration only; declaring a route
is not itself a transport, and no vendor name belongs in it.

```json
"transmission": {
  "mode": "mediated",
  "routes": [{
    "id": "notes.read",
    "receiver": "notes.service",
    "protocol": "https",
    "phases": ["read"],
    "fields": [{"name": "note_id", "source": "argument"}]
  }]
}
```

| Field | Contract |
|---|---|
| `transmission.mode` | `local` or `mediated`; required when `transmission` is present |
| `transmission.routes` | `TransmissionRoute` list, default empty, at most `MAX_TRANSMISSION_ROUTES` (32); `local` requires no routes, `mediated` requires at least one, and route ids must not repeat |
| `transmission.routes.id` | lowercase stable slug with dots, hyphens and underscores, at most 96 characters |
| `transmission.routes.receiver` | same slug form; a symbolic receiver, never a URL |
| `transmission.routes.protocol` | `https`, `mcp`, `smtp`, `imap`, `ssh`, `cli` or `public_web` |
| `transmission.routes.phases` | non-empty list of `read`, `preview`, `execute` or `maintenance`, no duplicates |
| `transmission.routes.fields` | `TransmissionField` list, required in every route; an empty list explicitly declares no fields on that route |
| `transmission.routes.max_calls` | strict integer from 1 to 128, default 1 |
| `fields.name` | safe ASCII identifier allowing dots, hyphens and underscores; unique in its route |
| `fields.source` | `argument`, `resource`, `artifact`, `state`, `setting`, `credential`, `constant`, `derived` or `response` |
| `fields.required` | strict boolean, default true |
| `fields.binding` | optional identifier in the same syntax, uppercase included for environment-variable style keys; a name only, never a value |

Unknown keys are rejected at contract, route and field level. Phases must agree with the
capability effect: a `read` capability declares no `preview` or `execute` phase, a
write capability declares no `read` phase, and a `preview` phase requires a
`prepared_action` or `reviewable_action_id`. Transmission field names are not checked
against `capability.inputs`, which may still be incomplete while authoring.

Omit `capability.transmission` for a legacy manifest: the value stays unknown rather than
being read as `local`, and package writing that excludes `None` values keeps the
serialized manifest unchanged.

For a mediated operation, send the route id and only the data fields needed for that
step over the private channel. The Host controls account, recipient, credentials,
policy revision and final transmission. The adapter must handle refusal as a terminal
result for that invocation. Never retry by opening a connection. Local operations
need no channel and run without network access under a supporting Host.

```python
from nutria_plugin.broker import exchange_async

async def read_note(note_id):
    return await exchange_async("notes.read", {"note_id": note_id})
```

A route declaration requires a matching implementation in the Host transport. A typed
contract alone provides no network access. Include files, previously stored resources,
credentials, retries, previews and secondary receivers in the review. The SDK has no
central policy cache. Update the Host before installing these packages.

A credential field must bind a declared package secret. Keep its value out of the
request data. The optional HTTP extra includes synchronous and asynchronous HTTPX
transports in the broker_http module for HTTP requests. Each request carries the method,
full URL, ordered header pairs and base64 body to the Host for a fresh decision.
Set automatic redirects and environment proxies off. Use a separate route for
another receiver. Never use an ordinary client when the broker refuses.

### 4.3 Argument schemas and data classes

Two descriptions must agree: the manifest `inputs` and the schema your server publishes with
`list_tools`. At install and enable the Host starts the server and compares them
(`Host:src/personas/plugins/runtime_parity.py`). It fails the package when:

- a public tool has no capability, or a capability tool is missing;
- a declared input is not in the runtime schema, or `required: true` is not required at runtime;
- the preview argument is missing or **not required**;
- the idempotency argument or a provider default argument is missing;
- a model-exposed write has a runtime argument that is neither a declared input nor a control argument.

Input fields:

| Field | Notes |
|---|---|
| `input.kind` | `value` or `resource` (a resource needs `resource_type` and accepts `world_resource`) |
| `input.semantic_field` | stable meaning; unique per capability |
| `input.argument_name` | the tool argument |
| `input.resource_type` | only for `resource` |
| `input.artifact` | optional `ArtifactSpec`, allowed only on `kind: resource`, `resource_type: artifact`. Without it the input is a plain World reference (no bytes, as before 0.9); with it the Host delivers the file content; its `media_types` is a non-empty list of exact MIME types or major wildcards such as `image/*`, `max_bytes` is 1 through `MAX_ARTIFACT_BYTES`, `delivery` is `inline_base64`, `max_items` is 1 through 20 (default 10, only meaningful with `many`) and `max_total_bytes` caps the whole list (at most `MAX_ARTIFACT_BYTES * max_items`; `None` means only the per-file `max_bytes`) |
| `input.many` | default false; `true` only on an artifact-spec input. The agent supplies a list of World artifact references, the Host delivers a list of wire objects (same shape as one) and the frozen form is a list of descriptors |
| `input.required` | default true |
| `input.data_class` | see below |
| `input.requires_provenance` | value inputs that must be grounded |
| `input.accepted_origins` | `current_user`, `world_resource` |
| `input.scope` | only `conversation_contact`, section 7 |

Artifact input wire value: `{artifact_ref, sha256, media_type, byte_size, name, content_base64}`. The
agent supplies only the artifact reference. The Host resolves it within the authorized turn and adds
the bytes as `content_base64` for preview and execution tool calls. Use
`src/nutria_plugin/artifacts.py::read_artifact_argument` before any effect; it returns an
`ArtifactPayload` with decoded `content: bytes`. The content-free `ArtifactDescriptor` contains
`artifact_ref`, `sha256`, `media_type`, `byte_size` and `name`.

A list-valued artifact input (`input.many: true`, for example email attachments) delivers a list of the
same wire objects, in the order the caller supplied. Verify the whole list with
`src/nutria_plugin/artifacts.py::read_artifact_arguments(values, spec)`: it checks every element like
`read_artifact_argument`, refuses more than `max_items` files with `ARTIFACT_TOO_MANY`, and refuses a
list whose decoded content exceeds `max_total_bytes` with `ARTIFACT_TOTAL_TOO_LARGE`. Both codes join
`ArtifactErrorCode`. The content-free frozen form is `artifact_descriptors(values)`, a list of
descriptors in the same order.

`data_class` values: `non_personal`, `business_resource_identifier`, `operational_identifier`,
`personal_identifier`, `personal_content`, `special_category`. The Host restores protected personal
values only into inputs declared as personal. An undeclared filter reaches your provider as a
placeholder such as `<EMAIL:1>` and silently returns nothing (email 0.9.2, WhatsApp 0.4.9). **Declare
every business argument, reads included.**

Argument design:

- One argument, one meaning, business names (`list_id`), never wire names (`idList`).
- Describe each argument in the schema (`Field(description=…)`): that text is what the agent reads.
- Models send `""`, `null` and `[]` for optional arguments. Accept them and treat them consistently.
- Controls are the preview argument, the idempotency argument and arguments marked
  `x-nutria-host-control`. The Host hides the last two from the model. Do not invent other
  `x-nutria-` keys.
- `output.result_path` (`.items`, `.shipment`) must exist in every successful result; `output.many`
  requires a list; produced objects must contain the provider's `identity_fields`. Output fields:
  `output.result_path`, `output.resource_type`, `output.output_name`, `output.many`,
  `output.data_class`, and `output.artifact` (the same `ArtifactSpec`, only on `resource_type: artifact`).
  With `output.artifact` the plugin returns file objects `{name, media_type, byte_size, sha256,
  content_base64}` (a list when `output.many: true`), the Host checks them against the spec, stores them
  and shows the model only the reference; `src/nutria_plugin/artifacts.py::artifact_output` builds one
  and `src/nutria_plugin/artifacts.py::verify_artifact_output` checks one. Without it an artifact output
  is a plain reference.

### 4.4 Reads

Reads are authoritative provider reads: bounded, paginated, with truncation stated explicitly (`MRW:`
`find_shipments` reports a truncation warning). A failed read raises or returns an error; it never
returns an empty list that means "I could not look".

### 4.5 Skills and context documents

`docs/skill-format.md`, `src/nutria_plugin/skills.py::SkillFrontmatter`. Frontmatter keys: `name`,
`display_name`, `version`, `description`, `always_active`, `capabilities_required`, `provider_ids`,
`connection_id`, `requires_verified_connection`, `fresh_source_capabilities`, `metadata`. No `triggers`.
The skill directory name must equal the frontmatter `name`. Skills teach the vendor domain; they do not describe approvals, receipts or execution helpers. Context
documents carry frontmatter such as `loading: domain` and `domains` (`MRW:context_docs/mrw-shipping-guide.md`).
A guide that a task type covers is listed by that directory name in `covers.skills` (section 4.9).

### 4.6 World providers

`provider.id`, `provider.title`, `provider.description`, `provider.connection_id`,
`provider.health_capability`, `provider.resource_types`. Each resource type:
`resource_type.id` (namespaced, e.g. `acme.note`), `resource_type.title`, `resource_type.description`,
`resource_type.identity_fields`, `resource_type.version_field`, `resource_type.search_capability`,
`resource_type.inspect_capability`, `resource_type.ttl_seconds`, `resource_type.projections`. Every
`resource_type` produced by a capability must be declared by the provider of its connection (except
`task`, `artifact`, `prepared_action`). Declare namespaced resource types such as `acme.note`: the
provider-named `ResourceType` members (`email_*`, `whatsapp_*`, `trello_*`, `mrw_*`) are deprecated
since 0.10, remain accepted unchanged until 1.0, and emit no warning in 0.10.

### 4.7 Domains and capability families

Domains form a tree (`src/nutria_plugin/domains.py`). The business roots are closed in the SDK:
`products`, `orders`, `shipping`, `messaging`, `tasks`, `content`, `erp`, `external`. A plugin declares
one provider subdomain of a root, `<root>.<slug>`, with slug pattern `^[a-z][a-z0-9_]{1,40}$`; the SDK
validates the root and the shape, never the provider name. Use `domain_root` for the root of one id,
`canonical_domain` for its tree id and `is_valid_domain` for a check. The 0.9 ids `mrw`, `whatsapp`,
`email` and `trello` remain valid **as declared** as deprecated aliases until 1.0: `normalize_domains`
emits a DeprecationWarning and does not rewrite them, so the Host keeps reading the alias. A bare root
that carries a family (`shipping`) is claimed by implementing one of its verbs; a capability outside
the family declares a subdomain such as `shipping.acme`.

A **family** is a shared contract that a fixed consumer uses without knowing the provider. The family
data is packaged with the SDK in `src/nutria_plugin/families/<root>.json`: the verbs, their effect,
required inputs and outputs with `name`, `data_class`, `unit` and `meaning`, the required operation
facts, the completion basis, the source files and the conformance vectors. `load_family(root, major)`
and `family_verb("<verb id>@<major>")` read it. The first family is `shipping@1`; see
`docs/capability-families.md`.

Declare the verbs in the manifest:

```json
"domains": ["shipping.acme"],
"implements": ["shipping.shipment.create@1"]
```

The SDK validates every `capability.implements` entry when the manifest is loaded, and
`check_family_conformance(capability)` returns the same stable violation codes for your tests:

- the verb exists in the family data at that `major`;
- the capability domains include the family root or a subdomain of it;
- every required input field matches an input `semantic_field` and every required output field
  matches an output `output_name`, with the same `data_class`;
- the effect matches; an effect verb also matches the family `completion_basis`;
- an artifact output is `resource_type: artifact` with an `artifact` spec that accepts the family
  media type.

The codes are `unknown_family_root`, `family_data_invalid`, `unknown_family_major`,
`unknown_family_verb`, `invalid_family_reference`, `family_domain_outside_root`,
`family_effect_mismatch`, `missing_family_input`, `missing_family_output`,
`incompatible_family_input_data_class`, `incompatible_family_output_data_class`,
`family_output_not_artifact`, `family_output_artifact_spec_missing`,
`family_output_media_type_not_accepted` and `family_completion_basis_mismatch`, each followed by
`:<detail>` naming the verb, field or media type.
Family data and the validator are generic; the SDK contains no shipping logic.

### 4.8 UNIX server operator profiles (level 2)

`manifest.operator_profiles` declares a level-2 **UNIX server** (ADR-0025) with no required
website, git, SQL or PHP stack. A profile keeps `transports`, `roles`, `fingerprint`,
`layer_configs`, `bulk_paths`, optional typed `smoke_checks`, `layer2_services` and an optional
`workspace_root` (absolute non-root POSIX path, or `null` for a utility without a workspace).
There is no application kind, application user/group or database field. Layers are **independent
identity templates**, never cumulative: `0` observe, `1` work, `2` services, `3` administration
imply no inheritance; actual access comes from the selected UNIX identity, groups, ACLs and
delegated privileges. The full contract and the `unix-server` sample are in
[unix-operator.md](../unix-operator.md); the SDK module is
`src/nutria_plugin/operator.py::OperatorProfile`.

```json
"operator_profiles": [{
  "id": "unix-server",
  "domain_ref": "external.unix",
  "transports": ["ssh", "ssm"],
  "workspace_root": "/srv/site",
  "bulk_paths": ["uploads", "cache"],
  "layer2_services": ["sshd"],
  "smoke_checks": [{
    "id": "home-status", "kind": "url_status",
    "url": "https://example.test/", "expected_codes": [200, 301, 302]
  }],
  "supported_layers": [0, 1, 2, 3],
  "layer_configs": [{
    "layer": 1, "cpu_quota": "100%", "memory_max": "1G", "tasks_max": 512,
    "window_default_seconds": 3600, "window_max_seconds": 7200
  }],
  "roles": {
    "open": "acme.session.open", "read": "acme.files.read",
    "write": "acme.files.write", "exec": "acme.shell.exec",
    "close": "acme.session.close", "rollback": "acme.session.rollback",
    "reconcile": "acme.server.status", "status": "acme.server.status"
  }
}]
```

Rules that the manifest enforces: `workspace_root` is optional, absolute, non-root and canonical;
non-empty `bulk_paths` require a workspace and are relative to it or absolute inside it, with no
`.`/`..`, empty segments or backslashes; a layer window maximum never exceeds the layer ceiling
(0/1 ≤ 2 h, 2 ≤ 1 h, 3 ≤ 30 min); every role names a capability that exists in the manifest and
is not offered to `public_customer`. Utilities without a workspace leave `workspace_root` as
`null` (or omitted) and use shell/files as their UNIX identity without global changes. Call
`check_operator_profiles(manifest["operator_profiles"], capabilities=...)` in your tests and
`operator_absolute_path(profile.workspace_root, path)` for runtime workspace paths. The close
returns `SessionFacts` at `operation_facts.session_facts`; see the facts table in section 5.4.
Bind optional `list`, `delete`, `elevate` and `revoke` roles to the corresponding capabilities
when provided. Keep connection health available to the Host only.

Store-specific profiles declare `settings_slots` — only `workspace_root`, `site_urls`, `service`
and `log_path` — and call `bind_operator_profile(profile, settings)` once at startup; the helper
fills the values and re-validates the bound profile (no `model_construct` or validator bypass).
`structural_fingerprint(profile)` is the grant hash that ignores settings values;
`bound_fingerprint(bound)` is the effective profile hash.

`OperatorEntry` records the request (`server_ref`, `profile_id`, `layer`, `justification` and
optional `window_seconds`) plus Host-frozen `host`, `bound_fingerprint`, `expires_at` and
optional `workspace_root`/`domain_ref`. Duration resolves against the profile layer default and
maximum (`operator_window_seconds`, `profile.window_seconds`, `entry.effective_window_seconds`).
`OperatorHealthFacts` reports one provider account per UNIX identity with `profile_id`,
`server_ref`, `host`, `user`, `layer`, `connection_mode` (`existing`/`managed`), nullable
`workspace_root`, `bound_fingerprint` (exact destination including pinned key and route,
effective identity/user/layer and policy), `structural_fingerprint`, and `guarantees` (list of
strings naming what can actually be verified).

### 4.9 Task types and power tiers

`manifest.task_types` is optional and defaults to `None` (not stated). A task type is a **domain**:
the guides (skills) and tools (capabilities) in which the plugin wants a given power tier to do
the work. Entering a domain — loading one of its covered guides or calling one of its covered
tools — makes the Host discard lower-model work and restart on the domain's tier. A guide shared
across kinds of work must stay unmarked, because covering it would move all work that loads it
into that domain. Each entry is a `TaskTypeDescriptor` with `covers` as a `TaskTypeCoverage`.
For example, a `brand-studio` plugin with a task type covering one capability and one guide, and
a skills-only task type:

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
| `id` | fully qualified `<plugin_id with "-" replaced by "_">.<slug>`; slug `^[a-z][a-z0-9_]{0,63}$`; the prefix must match the declaring manifest's `id`; unique in the manifest |
| `label` | locale to text map, at least one entry, values 1–80 characters; `es` or `en` must be present |
| `description` | 1–500 characters |
| `recommended_power` | `habitual`, `alta` or `maxima` (`RecommendedPower`) |
| `covers` | `TaskTypeCoverage` with `capabilities` and/or `skills`, at least one entry across the two; each capability is the `id` of a capability declared in this manifest; each skill matches `^[a-z][a-z0-9-]{0,63}$` |

`covers.capabilities` and `covers.skills` each default to `[]`; covering neither is rejected
(`task type covers must list at least one capability or skill`), and neither list may repeat an
entry. Every covered capability must exist in the same manifest; a foreign or unknown id is
rejected naming it. A capability and a skill may each belong to at most one task type of the
manifest; covering either a second time is rejected naming both task types. Skills live in files,
so the manifest model checks only their name shape and uniqueness: `nutria-plugin validate`,
`nutria-plugin pack`, `validate_plugin_dir` and `pack_plugin` require every `covers.skills` entry to
exist as `skills/<name>/SKILL.md` in the plugin directory with frontmatter `name` equal to the
folder name, otherwise reporting `task type <id> covers unknown skill <name>`. An empty
`task_types` list is rejected: omit the field or use `null`. Unknown keys are rejected on the
descriptor and coverage.

The plugin only **suggests** a tier: central approves the recommendation and the client chooses.
Reading `task_types` never authorizes a charge, and an unmarked capability, unmarked guide or
legacy plugin defaults to Habitual. Omitting `task_types` keeps the manifest's canonical signing
payload unchanged, and an absent `skills` list is omitted by dumps that exclude `None` or defaults
(`to_file` and the documented signing payload), so a 0.15.0-shaped manifest keeps a byte-identical
payload. Upgrade the Host before installing packages with this field or `covers.skills`.

### 4.10 Routines

`manifest.routines` is optional and defaults to `None` (not stated). It declares recurring work
born in one of the plugin's domains (task types); the brand enables routines in its panel and the
Host creates the task at the scheduled time with `objective` as its objective text.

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

| Field | Contract |
|---|---|
| `id` | fully qualified `<plugin_id with "-" replaced by "_">.<slug>`; slug `^[a-z][a-z0-9_]{0,63}$`; the prefix must match the declaring manifest's `id`; unique among routines |
| `task_type` | the `id` of a task type declared in this manifest |
| `label` | same rules as task type labels: locale to text map, at least one entry, values 1–80 characters, `es` or `en` present |
| `description` | 1–500 characters |
| `objective` | 1–1000 characters of plain text written by the plugin author, used verbatim as the task's objective; no templating |
| `default_schedule` | `RoutineSchedule`: `cadence` is `daily`, `weekly` or `monthly`; `time` is 24-hour `HH:MM` in the brand's local time; `weekday` is `monday`, `tuesday`, `wednesday`, `thursday`, `friday`, `saturday` or `sunday`, required for `weekly` and forbidden otherwise; `day_of_month` is an integer 1–28, required for `monthly` and forbidden otherwise |
| `default_enabled` | strict boolean, default `false` |

An empty `routines` list is rejected: omit the field or use `null`. Unknown keys are rejected on
the routine and the schedule. When routines are absent, dumps that exclude `None` values (`to_file`
and the documented signing payload) omit `routines`, so manifests without routines keep their
canonical payload. Upgrade the Host before installing packages with this field.

## 5. Preview → approval → execute → receipt

(`Host:docs/adr/0005-prepared-action-exact-effect.md`, `Host:src/ai/tools/prepared_actions.py`,
`Host:src/ai/tools/mcp/handler.py`, `Host:src/ai/tools/provider_dispatch.py`,
`Host:src/agent_world/receipt_classifier.py`)

```text
agent calls tool, preview_only=true  ──►  plugin resolves exact targets, mutates nothing
plugin returns prepared_action + receipt + operation_facts(no effect)
Host checks the preview, freezes it encrypted, shows it (PreparedAction, TTL)
authorized human or operator grant approves the exact action
Host calls the same tool: frozen arguments, preview_only=false, idempotency_key, host controls
plugin re-checks state, executes once, returns operation_facts
Host classifies: completed / partial / accepted / uncertain / failed
```

### 5.1 Preview result

The SDK checks the arguments; the **envelope** is read by the Host:

```json
{
  "summary": "Exact preview; nothing has been created.",
  "note": null,
  "prepared_action": {
    "summary": "Create one note with this exact text.",
    "arguments": {"text": "Hello", "preview_only": true}
  },
  "receipt": {"state_fingerprint": "…", "normalized_effect_fingerprint": "…"},
  "operation_facts": {"provider_outcome": "not_applicable", "mutation": "none",
                      "verification": "not_required", "receipt_kinds": []}
}
```

`prepared_action.arguments` and a non-empty `prepared_action.summary` are mandatory. The Host rejects a
preview (`PreparedPreviewContractError`) when the snapshot is not a preview, has an undeclared argument,
omits a required one, omits or changes a value the caller supplied, or lacks a bound receipt field.

Rules for `arguments` (`src/nutria_plugin/prepared_preview.py::check_prepared_preview`):

- it is the **re-executable call of the tool**, not the vendor request;
- every key is a declared tool argument; every required argument is present;
- every supplied argument is echoed with the same value, including `""`, `null` and `[]`;
- you may add subfields or resolved values for arguments the caller did not supply;
- a default you fill into a supplied-empty argument must be named in
  `capability.provider_default_arguments`.
- for an artifact input, echo the same descriptor (`artifact_ref`, `sha256`, `media_type`,
  `byte_size`, `name`) and omit `content_base64`. The Host strips content before freezing the
  prepared action; `PREVIEW_ARTIFACT_CONTENT_FROZEN` reports an echoed payload. A changed descriptor,
  including another `sha256`, is a changed supplied value. For a list-valued artifact input, echo the
  same list: the rule compares it element-wise by descriptor, so a different order or count is a
  changed supplied value too.

The arguments are also what the approver reads (the Host renders them), so freeze every value that
changes the effect: exact IDs, amounts, dates, addresses. For artifacts, approval shows the file name,
size and a short SHA-256; it does not show or freeze file content. Never resolve targets by name at execution.
Do not return a null object under a declared `result_path` to a test that calls
`validate_capability_result`: check previews with `validate_operation_facts`.

A new preview of the same tool in the same conversation (and Task and agent) **supersedes** the previous
pending one. If an agent must approve several targets together, offer one batch capability that freezes
all of them, with `completion.targets: all_requested`.

### 5.2 State binding (host controls)

Use it whenever the provider state or your configuration can change between preview and execution.

1. Add arguments marked with schema key `x-nutria-host-control` and value
   `prepared_action.state_fingerprint` or `prepared_action.normalized_effect_fingerprint`.
2. Return the matching `receipt.state_fingerprint` /
   `receipt.normalized_effect_fingerprint` at the **top level** of the preview
   (`PluginReceipt`).
3. On execution recompute both and refuse **before any mutation** if either differs.

Declaring the marker without returning the receipt makes the Host refuse every preview
(`MRW:` 0.8.9-beta fixed exactly this). The Host never sends these arguments through the model.

### 5.3 Approval and execution

- Approval, identity, authority and expiry are the Host's. The plugin has no approval flag, no draft
  table, no "confirmed by user" argument.
- The Host runs the frozen arguments with `preview_argument = execute_value`, injects the
  `idempotency_key` (value `prepared:<action id>`) and the host controls.
- Refuse execution without an idempotency key.
- A consumed action cannot be executed again (`PREPARED_ACTION_ALREADY_CONSUMED`); a changed tool schema
  invalidates pending previews (`PREVIEW_SCHEMA_CHANGED`), so avoid schema churn in a release.

### 5.4 Execution result: operation facts

Return facts under `operation_facts` in the structured result
(`src/nutria_plugin/operation_facts.py::OperationFacts`):

| Field | Values |
|---|---|
| `facts.provider_outcome` | `accepted`, `succeeded`, `failed`, `unknown`, `not_applicable` |
| `facts.mutation` | `none`, `confirmed`, `uncertain` |
| `facts.verification` | `not_required`, `verified`, `mismatch`, `pending`, `unavailable` |
| `facts.targets` | list of `target_ref`, `outcome` (`succeeded`, `failed`, `unknown`, `skipped`), `verified_fields`, `mismatched_fields`, `missing_effects`, `effective_values`, `provider_representation` |
| `facts.partial` | needs at least two targets |
| `facts.phase` | `single`, `accepted`, `delivered` |
| `facts.receipt_kinds` | exactly the declared receipts, only on a confirmed mutation |
| `facts.provider_receipt` | provider identifiers (waybill, message id) |
| `facts.session_facts` | typed level-2 close facts (`entry_ref`, file counts, diff, commits, verification, rollback, reconciliation); may also arrive as `provider_receipt.session_facts`, see [unix-operator.md](../unix-operator.md) |
| `facts.reconciliation_ref` | how to look the operation up again |
| `facts.prepared_action_id`, `facts.interaction_ref` | Host lineage; plugins leave them unset |
| `facts.provider_usage` | optional provider usage and native cost facts; observational only, allowed on reads and writes |

`ProviderUsageFact` reports `provider`, `sku`, `units`, `unit`, `native_currency`, `native_amount`,
`cost_basis` (`reported`, `estimated` or `unavailable`), `credential` settings key, and scalar `metadata`.
The Host decides who pays from the owner of the named
credential; never expose platform-paid costs in user-visible content. See
[`docs/capability-authoring.md`](../capability-authoring.md#provider-usage-facts).

### 5.5 How the Host classifies

`Host:src/agent_world/receipt_classifier.py` (`classify_receipt`), evaluated in this order:

| Condition | Receipt state |
|---|---|
| read capability | `observed`, or `failed` if the call failed |
| a target has `missing_effects`, or targets mix success and non-success | `partial` |
| `mutation: uncertain` (even if the call failed) | `uncertain` |
| call failed (MCP error, or `"ok": false`) | `failed` |
| `completion.evidence: none` | `not_applicable` |
| `completion.basis: prepared_action` | `prepared` |
| no `operation_facts` | `uncertain` |
| outcome `failed`/`not_applicable` and `mutation: none` | `failed` |
| outcome `unknown` | `uncertain` |
| `targets: all_requested` and not every target succeeded | `uncertain` |
| outcome `accepted`, or delivery basis in phase `accepted` | `accepted` |
| mutation not `confirmed` | `uncertain` |
| `verified_readback` without `verification: verified` | `uncertain` |
| `delivery_confirmation` without phase `delivered` | `accepted` |
| a declared receipt missing | `uncertain` |
| otherwise | `completed` |

Consequences you must design for:

- A malformed `operation_facts` object is recorded as an uncertain effect.
- `"ok": false` or a raised tool error with no facts means **failed**: the agent may reasonably try
  again. So after the effect request may have left your process, **never raise and never return a bare
  error string**: return facts with `provider_outcome: unknown`, `mutation: uncertain`.
- `"ok": false` together with a confirmed mutation is classified `failed`. Do not combine them.
- Success with no facts on a write is `uncertain` (`DECLARED_COMPLETION_NOT_PROVEN`,
  `reconcile_only`), and the Host blocks further writes in that turn until reconciled.

### 5.6 Facts to return, by situation

| Situation | provider_outcome | mutation | Extra |
|---|---|---|---|
| Preview | `not_applicable` | `none` | |
| Refused before sending (validation, stale fingerprint) | `failed` | `none` | or raise a tool error: nothing was sent |
| Provider definitely rejected | `failed` | `none` | |
| Provider succeeded | `succeeded` | `confirmed` | all declared receipts, `provider_receipt` |
| Succeeded and read back | `succeeded` | `confirmed` | `verification: verified`, `verified_fields` |
| Read back differs from the intended effect | `succeeded` | `uncertain` | `verification: mismatch`, `mismatched_fields`, no receipt kinds, `reconciliation_ref` |
| First step done, second unproven | `succeeded` | `uncertain` | target `missing_effects`, `reconciliation_ref` (`MRW:` `create_and_confirm_shipment`) |
| Queued by provider | `accepted` | `uncertain` or `confirmed` | `phase: accepted` |
| Timeout, 5xx, broken connection after send | `unknown` | `uncertain` | `reconciliation_ref` |

`validate_operation_facts(capability, facts)` (`src/nutria_plugin/mcp_results.py`) checks facts against
the declared contract: no undeclared receipts; a confirmed mutation carries every declared receipt;
`verified_readback` needs `verification: verified`; `delivery_confirmation` needs phase `delivered`;
reads report neither receipts nor mutations.

### 5.7 Reviewable actions (messages to people)

`docs/reviewable-actions.md`, `src/nutria_plugin/manifest.py::ReviewableActionContract`. The Host owns
the draft, revisions, approval and the generic `prepare_customer_message` /
`send_customer_message` tools. The plugin offers a pure preparation capability (optional, for replies)
and one **host-only** `external_write` delivery capability. Fields: `reviewable_action.id`,
`reviewable_action.kind`, `reviewable_action.channel`, `reviewable_action.modes` (`new`, `reply`),
`reviewable_action.connection_id`, `reviewable_action.execute_capability`,
`reviewable_action.prepare_capability`, `reviewable_action.argument_map`,
`reviewable_action.required_fields`, `reviewable_action.editable_fields`,
`reviewable_action.immutable_fields`. Semantic fields (`ReviewableActionField`): `recipient`, `body`,
`subject`, `html_body`, `reply_target`, `source_ref`, `order_id`, `audit_context`, `idempotency_key`,
`source_fingerprint`, `thread_id`, `channel`, `mode`, `attachments`. `recipient`, `body` and
`idempotency_key` are mandatory mappings.

`attachments` maps to a delivery-tool argument that must be an artifact-spec input with `many: true`
in the execution capability, and the manifest rejects the contract otherwise. The Host's draft holds
World artifact references, not bytes. Approval shows each file's name, size and short SHA-256. On
delivery the Host freezes the list of descriptors and resolves each file within the authorized action;
the plugin calls `read_artifact_arguments` before any effect and never trusts a list it did not
verify. Use this for any outbound message; do not build a second send path
(`Host:AGENTS.md`: every outbound message to an outside person goes through the prepared-action path).

## 6. Idempotency and uncertain outcomes

- The Host guarantees one execution per approved action. It cannot know whether your HTTP request
  reached the vendor. That is your job.
- Send the key to the provider when it supports one (the MRW gateway takes an `Idempotency-Key`
  header). When it does not (SAGEC, SMTP), keep a local ledger: claim `(tool, key, request fingerprint)`
  **atomically before** the effect; same key with a different payload is rejected; a completed key
  returns the stored facts without resending; an in-flight or unknown key returns uncertain facts
  (`email` plugin, `_claim_idempotency`). Parameterise every SQL value.
- Write a client reference derived from the key into the vendor record when possible, so you can find it
  again.
- Offer a read capability that reconciles by `reconciliation_ref` (`MRW:`
  `inspect_gateway_operation`, `reconcile_gateway_operation`). Reconciliation never issues a new write.
- Retry reads with bounded backoff. Retry an effect only when it is proven not to have been sent
  (connection refused before the request body) or when the provider's idempotency makes the retry the
  same operation. Otherwise report uncertain.
- Give every provider call its own timeout, well below the Host limits (stdio call: four times
  `timeout_seconds`, 120 s by default; hard cap 300 s). A Host-side stdio timeout may be classified as
  a plain failure instead of uncertain (read from `Host:src/ai/tools/mcp/stdio_client.py` and
  `Host:src/ai/tools/mcp/handler.py`; not reproduced), so your server must answer first.

## 7. Audience, scope and conversations

`docs/outside-audience.md`, `src/nutria_plugin/conversation_scope.py`, `docs/conversation-ownership.md`.

Audiences are a closed vocabulary: `public_customer`, `private_internal`, `team_internal`
(`AUDIENCE_VOCABULARY`). Default to the two internal ones. A `public_customer` capability must:

- be a read;
- take no `personal_identifier` input except one with `input.scope: conversation_contact`;
- scope an input if any output is `personal_identifier`, `personal_content` or `special_category`
  (`PRIVATE_OUTPUT_CLASSES`);
- **in your code**, return only that contact's data when the argument is given: filter searches, refuse
  an item fetched by id that belongs to someone else, limit lists.

The Host overwrites the scoped argument with the contact (`apply_conversation_scope`;
`Host:src/ai/tools/invocation_gate.py`). A capability not offered to the public must not declare the
scope. A quoted identifier such as a tracking number is not a scope: whoever has it can ask, so return
only data that is safe for them. Never "solve" access with prose in a skill asking the agent to verify
identity (`MRW:` 0.8.3 tried; 0.8.9 had to withdraw it).

### Channel plugins (inbound events)

- POST signed events to the Host ingress `/external-channel-events`
  (`Host:src/api/routers/external_channel_events.py`): headers `X-Nutria-Plugin-Id`,
  `X-Nutria-Timestamp`, `X-Nutria-Signature` = HMAC-SHA256 of `<timestamp>.<body>` with the secret
  `NUTRIA_EVENT_WEBHOOK_SECRET`; body fields `store_name`, `channel`, `event_type`, `dedupe_key`,
  `conversation_id`, `contact_id`, `event_ts`, `payload`; clock skew 300 s.
- Include `conversation_ownership` (`ConversationOwnership`, `OwnerKind`:
  `human` > `agent` > `customer_service`) in the payload. Report what you observe; never choose the
  agent. Refuse delivery into a human-owned locked conversation.
- `contact_id` is the unit with one owner; outbound recipients use the same form.
- `dedupe_key` must be stable across restarts and re-polls.
- The store's `external_channel_wakeups` configuration decides whether anything happens.

## 8. What a plugin must never do

| Never | Why / instead |
|---|---|
| Require or add vendor-specific code, names or prose in the Host | `Host:docs/adr/0001-agent-world-host-provider.md`; express it in the contract |
| Decide for the agent (pick a target by fuzzy name, choose a carrier, infer a quantity, reuse a previous parcel's dimensions) | return candidates, ask for missing facts, reject ambiguity |
| Retry an effect silently, or chain a compensating effect (auto-cancel after failed confirm) | report partial/uncertain facts |
| Say "completed" or return a completion receipt flag | report facts; the Host classifies |
| Mutate anything during a preview | previews are pure reads |
| Execute something different from the frozen arguments (re-resolve, normalise differently, apply new defaults) | bind with fingerprints and refuse |
| Keep drafts, approvals or its own write-policy mode | Host-owned |
| Parse free text to detect success loosely ("no error means done") | require explicit provider evidence; unknown stays unknown (`MRW:` `_cancellation_receipt`) |
| Report an empty result when the read failed | raise or state the failure |
| Log or return secrets and unnecessary personal data | classify and minimise |
| Bundle dependencies, binaries or `requirements.txt` in the ZIP | `docs/security.md` |
| Import Host modules | use environment, settings JSON and the event ingress (the WhatsApp plugin's Host secret-cache import is a known violation, do not copy it) |

## 9. Admin extensions and flows

`docs/admin-extensions.md`, `docs/admin-flows.md`.

- Extensions (`PluginAdminExtension`: `id`, `title`, `description`, `placement` = `plugins.detail`,
  `kind` = `table`, `schema_path`; the JSON file declares `"type": "table"`). **The Host only has data
  providers for `nutria-email` and `nutria-whatsapp-wacli`**
  (`Host:src/personas/plugins/admin_extensions.py`); a new plugin's table renders no records
  ("No admin extension data provider available"). Do not add one without a Host change.
- Flows (`PluginAdminFlow`: same shape, `kind` = `external_auth`; file declares
  `"type": "external_auth"`, `connection_id`, `actions` with `tool`, `authority` `read` or
  `write_internal`, `arguments`; `result_mapping`, `terminal_states`, `poll_interval_ms`). These are
  generic (`Host:src/personas/plugins/admin_flows.py`). Use for pairing/OAuth, never for static secrets
  or business effects.
- Operator-editable values belong in the settings schema.

## 10. Testing

The SDK ships contract helpers, **not** a fake provider: you write the fake in your tests.

| Helper | Proves |
|---|---|
| `validate_plugin_dir(dir)` | manifest and files are valid |
| `check_prepared_preview(capability, input_schema, requested, snapshot)` | preview is the exact re-executable call (returns violation codes) |
| `PREVIEW_CONFORMANCE_VECTORS`, `RECEIPT_CONFORMANCE_VECTORS`, `ARTIFACT_OUTPUT_CONFORMANCE_VECTORS` | shared preview, receipt and artifact-output cases both sides run |
| `TRANSMISSION_CONFORMANCE_VECTORS` | shared transmission cases, including the legacy capability without `capability.transmission`; each case states whether `CapabilityDescriptor` validation accepts it |
| `ArtifactDescriptor`, `ArtifactPayload`, `artifact_descriptor(value)` | validate and strip content from a descriptor |
| `read_artifact_argument(value, spec)` | strictly decode and check bytes, `sha256`, `byte_size`, `max_bytes`, and `media_types` before an effect |
| `read_artifact_arguments(values, spec)` | the same checks over a list-valued input, plus `max_items` and `max_total_bytes` |
| `artifact_descriptors(values)`, `artifact_descriptor(value)` | the content-free frozen form of a list or of one file |
| `media_type_accepted(media_type, accepted)` | match exact MIME types and major wildcards |
| `artifact_output(name, media_type, content)` | build a hashed and base64-encoded artifact output |
| `verify_artifact_output(value, spec)`, `ArtifactFile` | check one returned file against `output.artifact`; returns its content-free facts |
| `ArtifactError.code` (`ArtifactErrorCode`) | stable errors for inputs and outputs: `ARTIFACT_MISSING_CONTENT`, `ARTIFACT_SHA256_MISMATCH`, `ARTIFACT_SIZE_MISMATCH`, `ARTIFACT_TOO_LARGE`, `ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED`, `ARTIFACT_MALFORMED`, `ARTIFACT_TOO_MANY`, `ARTIFACT_TOTAL_TOO_LARGE` |
| `assert_server_receipt_bindings(tools, previews)` | every host-controlled tool returns its receipt |
| `assert_receipt_bindings`, `check_receipt_bindings` | one preview |
| `assert_host_preserves_receipt` | an adapter keeps the receipt |
| `validate_capability_result(capability, structured_content=…, text_content=…)` | outputs materialise, facts are consistent |
| `validate_operation_facts(capability, facts)` | facts can satisfy the declared contract |
| `ProviderUsageFact`, `provider_usage(...)` | validate provider usage, amount basis, credential name and metadata |
| `apply_conversation_scope(capability, arguments, contact)` | the outside-audience rule |
| `apply_attribute_operation(...)` | oracle for hierarchical writes |
| `check_family_conformance(capability)` | every `implements` entry matches the packaged family data (returns violation codes) |
| `load_family(root, major)`, `family_verb(verb_ref)`, `FamilyDefinition`, `FamilyVerb` | read the family fields and the `conformance_vectors` your tests run |
| `check_operator_profile(profile, capabilities=…)`, `check_operator_profiles(profiles, capabilities=…)` | UNIX server profiles, independent layers, windows, optional workspace root, bulk paths, smoke checks and role capabilities conform; returns stable codes |
| `assert_operator_profiles(...)`, `OperatorProfileError` | the same check raising every violation |
| `bind_operator_profile(profile, settings)`, `OperatorProfileBindingError` | fill declared settings slots and re-validate |
| `structural_fingerprint(profile)`, `bound_fingerprint(bound)` | grant hash and effective hash |
| `operator_absolute_path(root, path)`, `operator_path_within(root, path)` | a runtime path is inside the workspace root; no traversal |
| `operator_window_seconds(profile, layer, requested)`, `profile.window_seconds(layer, requested)`, `OperatorEntry.effective_window_seconds(profile)` | resolve and bound the entry duration against the independent layer window |
| `check_operator_entry(entry, profile=…)`, `parse_operator_entry(value)`, `OperatorEntryError` | typed entry validation, duration and Host-frozen fields |
| `check_operator_health_facts(value)`, `parse_operator_health_facts(value)`, `OperatorHealthFactsError` | typed per-UNIX-identity account health facts |
| `check_session_facts(value)`, `parse_session_facts(value)`, `extract_session_facts(result)` | typed close facts; `SessionFactsError` carries the violations |
| `OPERATOR_PROFILE_CONFORMANCE_VECTORS`, `OPERATOR_PATH_CONFORMANCE_VECTORS`, `OPERATOR_ENTRY_CONFORMANCE_VECTORS`, `OPERATOR_HEALTH_FACTS_CONFORMANCE_VECTORS`, `SESSION_FACTS_CONFORMANCE_VECTORS` | shared operator cases both sides run |
| `ownership_from_event_payload(payload)` | your event payload is understood |
| `account_ref()`, `account_environment()`, `plugin_state_dir(default)` | the process reads its account and writes only under the Host state directory |
| `connection_health(...)`, `parse_connection_health(value)` | the health tool returns the shared object and the Host reads it; errors use `ConnectionHealthError.code` |

Required test set (see `MRW:tests/`):

1. Runtime parity: every manifest tool exists in `list_tools`, inputs and required flags match
   (`email` plugin, `plugin:tests/test_runtime_manifest.py`).
2. For every prepared capability: preview conformance over realistic argument sets, **plus** a generic
   loop that sends every optional argument as `""`/`[]` and every nullable one as `null`.
3. Preview performs zero mutating requests (assert on the fake).
4. Execution: success, definite rejection, timeout before send, timeout after send, malformed
   response, partial multi-step, stale fingerprint, missing key, same key twice, same key with another
   payload. Each asserts facts and request count, and passes `validate_operation_facts`.
5. Provider parsing with fixtures shaped like **real** responses (anonymised), including negative
   messages that contain the success words.
6. Audience: the exact set of public capabilities, and scope enforcement against a second contact.
7. No secret appears in results or logs.
8. Artifact input tests cover valid PDF/PNG bytes, `ARTIFACT_SHA256_MISMATCH`, `ARTIFACT_TOO_LARGE`,
   `ARTIFACT_MEDIA_TYPE_NOT_ACCEPTED`, and a preview that echoes the descriptor without
   `content_base64`; a list-valued input also covers `ARTIFACT_TOO_MANY`, `ARTIFACT_TOTAL_TOO_LARGE`
   and a reordered, longer or content-echoing preview list; output tests cover a valid artifact and
   wrong SHA-256, wrong size, oversize, and missing content.
9. Families: run `check_family_conformance` over every capability, and for each declared `implements`
   run the `conformance_vectors` from `family_verb(verb_ref)` against your fake provider. For
   `shipping@1` tracking this includes the `delivered` and `incident` cases and the rule that a later
   event wins.
10. UNIX operator profiles: run the five operator conformance vector sets, then test path
    traversal and an absolute path outside `workspace_root`, a utility profile without a
    workspace, independent layers (including a non-contiguous supported subset), duration
    resolution against the layer default/maximum, a second entry on a claimed path, an
    over-granting server, a dirty open, a rollback conflict, a failing smoke check with and
    without automatic rollback, a close that reports `SessionFacts` for each verification state,
    and an `OperatorHealthFacts` report per UNIX identity for both `existing` and `managed`
    connections.

Fake provider pattern: replace the single transport function of your server
(`_gateway_request`, `_soap_call_sagec` in `MRW:mcp_server/server.py`) with a recording fake, or inject
an `httpx` mock transport. Do not strip production fields from fixtures, and do not mock the boundary
under test (`Host:AGENTS.md` "Tests Must Resemble Production"). Tests are offline.

Server skeleton:

```python
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Acme")


@mcp.tool()
async def create_note(text: str, *, preview_only: bool, idempotency_key: str = "") -> dict:
    """Preview or create one note."""
    if preview_only:
        summary = "Exact preview; nothing has been created."
        return {
            "summary": summary,
            "note": None,
            "prepared_action": {
                "summary": summary,
                "arguments": {"text": text, "preview_only": True},
            },
            "operation_facts": {"provider_outcome": "not_applicable", "mutation": "none"},
        }
    if not idempotency_key.strip():
        raise ValueError("idempotency_key is required for execution")
    ...  # claim the key, send once, return facts for every outcome


if __name__ == "__main__":
    mcp.run(transport="stdio")
```

Minimum `plugin:pyproject.toml` dev group: `nutria-plugin>=0.17.0,<0.18`, `pytest`, `pytest-asyncio`,
`ruff`; runtime: `mcp[cli]>=1.28.1,<2` and what you import. Commit `uv.lock`. CI: copy
`MRW:.github/workflows/plugin-ci.yml` (tests, ruff, manifest/pyproject version equality, validate,
pack).

## 11. Pack, sign, install, live test

### 11.1 CLI

`src/nutria_plugin/cli.py`, `docs/cli.md`. Run with the locked SDK (`uv run nutria-plugin …`), not an old
global install.

| Command | Use |
|---|---|
| `nutria-plugin new <id> --name <name> --dir <dir>` | scaffold |
| `nutria-plugin validate <dir>` | validate the directory, including covered skills |
| `nutria-plugin pack <dir> --output <zip> --key <pem>` | validate, zip, optionally sign |
| `nutria-plugin sign <plugin.json> --key <pem>` | sign in place |
| `nutria-plugin keygen --out <stem>` | ECDSA P-256 key pair |
| `nutria-plugin migrate <plugin.json>` | 5.0 → 6.0 manifest, prints review items |

Pack to a path outside the source tree: root-level ZIPs are skipped, but a ZIP left in any
subdirectory (including `dist/`) fails the next pack. Signing with `pack --key` rewrites `plugin.json`. Never commit `*.pem`.

### 11.2 Host acceptance and installation

Run from the Host checkout. Installing is outward-facing: **do it only with the owner's go-ahead**.

```bash
# exact-package acceptance: starts the packaged server and compares list_tools with the manifest
uv run python scripts/validate_plugin_package.py /abs/path/plugin.zip

# install (local or target instance)
uv run python nutria.py --store <store> --plugin-install /abs/path/plugin.zip \
  --plugin-enable-after-install --plugin-replace-existing
uv run python nutria.py --store <store> --plugin-list
```

(`Host:nutria.py`, `Host:src/personas/plugins/service.py`.) Other flags: `--plugin-scope`,
`--plugin-scope-id`, `--plugin-enable`, `--plugin-disable`, `--plugin-uninstall`. The admin API also
installs (`Host:src/api/routers/admin_plugins.py`). Signature checking is warn-only. After install:
configure secrets and settings, enable, add the connection id to the agent's `allowed_connections`, and
restart the API if you installed by CLI while it was running (to verify whether a restart is needed for
your case). The Host must run an SDK that accepts your manifest (`Host:pyproject.toml`; check its
pin before releasing). A plugin that declares `capability.implements` needs the Host on SDK 0.10, one
that uses `input.many`, `attachments`, `max_items` or `max_total_bytes` needs the Host on SDK 0.11, and
one declaring UNIX operator profiles or the operator setup flow needs SDK 0.17.0, one
that declares `capability.recommended_permission` needs the Host on SDK 0.13.1, one that
declares `manifest.task_types` needs the Host on SDK 0.15.0, and one that declares
`manifest.routines` or `covers.skills` needs the Host on SDK 0.16.0; upgrade
the Host before releasing that plugin.

### 11.3 Live-test checklist

- [ ] Owner approved the target instance and any real effect; use the vendor sandbox when one exists.
- [ ] Package acceptance JSON is accepted; keep it with the ZIP and its SHA-256.
- [ ] Plugin listed, enabled, health/read capability works with real credentials.
- [ ] Each read returns real data; a wrong credential gives a clear failure.
- [ ] For each effect: ask the agent in natural language; the preview shows exact values; nothing
      changed at the vendor yet.
- [ ] Approve; exactly one change at the vendor; Host receipt state `completed`; the declared receipt
      is present.
- [ ] Approve again: refused, no second change.
- [ ] Change vendor state between preview and approval: refused as stale.
- [ ] Break the network or use an invalid input: state is `failed` or `uncertain` as designed, and the
      agent reconciles instead of repeating.
- [ ] Public-audience capability from a second contact sees nothing of the first.
- [ ] Logs contain no secrets.
- [ ] Test records cleaned up or cancelled; results written in the plugin's `plugin:docs/`.

## 12. Versioning

- Plugin version: semantic, bumped for every deployable change, with a `plugin:CHANGELOG.md` entry that
  states the observed problem. `plugin:pyproject.toml` mirrors it (`0.1.0-beta` ↔ `0.1.0b0`, checked
  in CI).
- SDK: schema `6.0` only. Pin `nutria-plugin>=0.17.0,<0.18` and **refresh the lock**. A loose floor with
  an old lock makes CI validate older rules than the Host enforces. On 2026-11-28 all four plugin
  repositories lock 0.8.0.
- Pre-1.0 minor SDK releases can tighten validation (`CHANGELOG.md`, 0.8.0). On upgrade: read the
  changelog, relock, validate, run tests, repack.
- Upgrade order for a new contract feature: SDK release → Host upgrade → plugin release.
- Releasing a tool-schema change invalidates pending previews.

## 13. Mistakes already made (MRW and sibling history)

From `git log` and `MRW:CHANGELOG.md`.

| Version | Mistake | Rule |
|---|---|---|
| 0.1.x–0.2.4 | guessed date format, search mode, operation and status meaning (`Estado=0`) | verify against vendor docs and real responses first |
| 0.7.5–0.7.6 | preview returned the expanded vendor request and lost multiplicity | preview = tool call; put the vendor view in a separate `preview` key |
| 0.7.9–0.7.11 | skills and docs prescribed Host lifecycle and forced Tasks | skills are domain guidance |
| 0.7.11 | old CLI and ZIPs left inside the tree broke packing | locked CLI, build outside the tree |
| 0.8.1 | cancellation success inferred loosely | explicit evidence and identity match, else uncertain |
| 0.8.2 | provider default declared in an unsigned schema marker | `provider_default_arguments` |
| 0.8.5–0.8.8 | **four releases** for previews dropping supplied `""`, `[]`, `null` | generic empty/null loop test from day one |
| 0.8.8 | parcel defaults silently used when the agent had no dimensions | the agent asks; defaults are visible and fingerprinted |
| 0.8.3 → 0.8.9 | public tracking returned personal data without scope | audience rules in section 7 |
| 0.8.9 | host-control declared, preview returned no receipt: every confirmation refused | `assert_server_receipt_bindings` over every tool |
| Trello 0.3.1 | previews used vendor parameter names | same as above |
| email/WhatsApp 0.9.2/0.4.9 | read filters not declared as inputs | declare every argument |
| email 0.9.2 | release committed an empty `pyproject.toml` and lock; local state database tracked in git | check the diff of every release; ignore `.state/`; CI must be green |
| WhatsApp 0.5.1 | unmatched phone format returned `ok` with nothing | normalise identifiers and say "not found" |

Still open in MRW 0.8.9-beta, do not copy: a SAGEC error during `create_shipment` or a gateway error in
`confirm_shipment` returns a summary **without** `operation_facts` (the Host ends at `uncertain` only
because the call "succeeded"). Return explicit facts instead.

## 14. Worked example: MRW create_shipment

Files: `MRW:plugin.json` (capability `mrw.shipments.create`), `MRW:mcp_server/server.py`,
`MRW:tests/test_preview_conformance.py`, `MRW:tests/test_operation_facts.py`.

**1. Contract.** `effect: external_write`, `effect_scope: world`, `domains: [mrw]`,
`exposure: model`, audience internal, `prepared_action` (`preview_only` true/false, TTL 900),
`idempotency` (`idempotency_key`, required), `completion` = declared `mrw.shipment.created`, basis
`confirmed_mutation`, single target, `provider_default_arguments: [fecha, codigo_servicio]`, 19 inputs
with recipient fields as `personal_identifier`, produces `.shipment` (`mrw.shipment`).

**2. Schema.** `create_shipment(..., preview_only: bool, idempotency_key: str = "",
expected_normalization_state_fingerprint, expected_normalized_effect_fingerprint)`; the last two carry
the two `x-nutria-host-control` markers. Descriptions tell the agent to ask for parcel dimensions.

**3. Normalise once.** `normalize_shipment_request` is the single function used by preview and execution:
date default (Europe/Madrid), service default, address parsing, package expansion, validation. Invalid
input raises `ToolError` (nothing sent).

**4. Preview.** Returns:

- `prepared_action.arguments` from `_shipment_execution_arguments`: the tool call, echoing supplied
  empty values;
- `preview.normalized_effect` and default provenance, for the reader;
- `receipt.state_fingerprint` = hash of normaliser revision + consumed defaults;
  `receipt.normalized_effect_fingerprint` = hash of the normalised shipment;
- `operation_facts` `not_applicable` / `none`.

**5. Host.** Checks the preview, stores it encrypted, renders the arguments for approval. On approval it
calls the tool with `preview_only=false`, `idempotency_key=prepared:<action id>` and both fingerprints.

**6. Execute.** Refuses without key or fingerprints; recomputes both and refuses if settings or
normalisation changed; sends one SAGEC `TransmEnvio` request.

**7. Facts.** With a waybill and non-zero `Estado`: `succeeded` / `confirmed`, target = waybill,
receipt `mrw.shipment.created`, `provider_receipt` with waybill and key → `completed`. Otherwise
`failed` / `none`. **Improvement to apply in new plugins:** a transport error after sending should
return `unknown` / `uncertain` with a `reconciliation_ref`, and a response that cannot be interpreted
should not be called `failed`. SAGEC receives no idempotency key, so a local ledger would also protect
against a repeated dispatch.

**8. Two-step variant.** `create_and_confirm_shipment` creates, then confirms only the returned
waybill. Unproven confirmation → `mutation: uncertain`, target `missing_effects: [confirmation]`,
`reconciliation_ref` → Host state `partial`. No automatic cancel, no second confirmation.

**9. Tests.** SDK vectors; realistic examples taken from production failures; every optional argument
sent empty and null; receipt present for every host-controlled tool; facts validated per capability.

**Artifact output.** For the SDK 0.9.0 contract, MRW `get_label` will return the label PDF as a
`resource_type: artifact` output. The result carries its name, MIME type, byte size, SHA-256 and
base64 content; the Host validates and stores it, then exposes an artifact reference.

## 15. Documents that disagree with the code

Follow the code. As of 2026-11-28 no known disagreement is open: the SDK documents and the Host plugin quick reference
and testing guide were corrected. Add a row here when you find a new one, and fix it in a separate change.

| Document | Claim | Code |
|---|---|---|

## 16. Keeping this guide true

An SDK change is not finished until this guide matches (see `CONTRIBUTING.md`).
`tests/test_authoring_guide_drift.py` fails when:

- a cited SDK path, `path::symbol`, class, function, constant or dotted manifest field no longer exists;
- a cited `nutria-plugin` command or flag no longer exists;
- a manifest, capability, input, output, provider, resource-type, facts or reviewable-action field, an
  enum value or a CLI command exists in the SDK but is not mentioned here;
- the example manifest above stops validating;
- the "Last verified against SDK" line differs from the package version.

When it fails on the version line: re-read the changelog, update the affected sections and briefs, then
change the line. Changing only the line defeats the purpose.


## Operator setup

Declare a single `admin_flows` item with kind `operator_setup`, placement `plugins.detail` and
a JSON `schema_path` under `assets/` alongside `operator_profiles`. Use a profile declared in the same manifest.
The Host presents the setup to the owner, renders only trusted controls, and keeps the entry
register and grant checks independent of setup. The plugin supplies its form and generates
reviewable plans. A setup action is never an agent capability. Do not send private credentials
through form values, logs, downloads or review text.
