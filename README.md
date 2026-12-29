# nutria-plugin SDK

SDK for building, validating, signing, and packaging Nutria plugins.

Release `0.17.0` accepts only manifest schema `6.0`. Capabilities use their real
business effect (`read`, `write`, or `external_write`); preparation is expressed
by producing `prepared_action`, not by a workflow-phase effect. Every parsed
requirement resolves `task_context` to `required`, `optional`, or `forbidden`,
with `optional` as the schema default. There is no legacy manifest compatibility.

ChatBotNutralia owns task context, reviewable drafts, revisions, approval,
idempotency, and completion receipts. Plugins own authoritative provider reads
and exact delivery of an approved snapshot.

SDK 0.10 added a domain tree (closed business roots and provider subdomains, with
the 0.9 provider ids as deprecated aliases) and capability families: shared
contracts for a fixed consumer, declared with `capability.implements` and checked
against packaged family data (`shipping@1` is the first). See
[docs/capability-families.md](docs/capability-families.md). It also added
per-account plugins (`accounts.mode`, `account_ref()`, `account_environment()`,
`plugin_state_dir()`) and a connection health contract (`health`,
`ConnectionHealth`, `connection_health`, `parse_connection_health`). See
[docs/plugin-authoring/README.md](docs/plugin-authoring/README.md) sections 3.4
and 3.5.

SDK 0.11 adds list-valued artifact inputs (`input.many`, `ArtifactSpec.max_items`,
`ArtifactSpec.max_total_bytes`, `read_artifact_arguments`) and the
`ReviewableActionField.ATTACHMENTS` semantic field, so an approved customer
message can carry several files. See
[docs/plugin-authoring/README.md](docs/plugin-authoring/README.md) sections 4.3,
5.1 and 5.7.

SDK 0.17.0 adds the ADR-0025 generic UNIX server operator contract:
optional `operator_profiles` declare independent UNIX layer templates (0 observe / 1 work /
2 services / 3 administration, not cumulative), an optional absolute non-root
`workspace_root` or `None`, retained git-excluded `bulk_paths`, layer-2 services, optional
typed smoke checks, per-layer resource limits and entry windows, and the role map to
capability ids. No website, git, SQL or PHP stack is required, and there is no application
kind/user/group or database field. `OperatorEntry` records `server_ref`, `profile_id`,
`layer`, `justification`, optional `window_seconds` and Host-frozen `host`,
`bound_fingerprint`, `expires_at`, optional `workspace_root`/`domain_ref`.
`OperatorHealthFacts` reports one provider account per UNIX identity with profile, server,
host, user, layer, `connection_mode` (`existing`/`managed`), nullable `workspace_root`, bound
and structural fingerprints and verifiable `guarantees`. Typed `SessionFacts` travel in
`operation_facts` with the stable runtime operator error codes (including
`OPERATOR_LAYER_NOT_GRANTED` and `OPERATOR_CERTIFICATE_EXPIRED`). See
[docs/unix-operator.md](docs/unix-operator.md).
SDK 0.12.2 adds optional `OperationFacts.provider_usage` records so plugins can
report provider usage and native prices. The Host attributes costs from the
owner of the named credential; plugins must not show platform-paid costs in
user-visible content. See
[docs/capability-authoring.md](docs/capability-authoring.md#provider-usage-facts).
SDK 0.13.1 adds optional `capability.recommended_permission` (`without_asking`,
`without_asking_when_requested`, or `ask`): the plugin's recommendation, never a grant, for
whether the agent may act without asking a person. `without_asking` covers scheduled or
background work too; `without_asking_when_requested` covers only a turn answering a person's
request, so recommend it for anything that spends money or provider quota. The Host decides,
and an administrator may later override it per brand. It is allowed only on `write`
capabilities. See [docs/manifest.md](docs/manifest.md#recommended-permission).

SDK 0.14.0 adds optional `capability.transmission` declarations for local work and
Host-mediated requests. Each route names a receiver, protocol, phases, field origins and
a call limit. A supporting Host enforces policy before transmission. Install that Host
before deploying new manifests. See the [broker API](docs/python-api.md#transmissions).

SDK 0.15.0 adds optional `manifest.task_types`: plugins declare the kinds of work they do
with a recommended power tier (`habitual`, `alta`, or `maxima`) and the capabilities they
cover. The plugin suggests a tier, central approves it, and the client chooses; reading it
never authorizes a charge. Upgrade the Host before installing packages with this field.
See [docs/manifest.md](docs/manifest.md#task-types-and-power-tiers).

SDK 0.16.0 lets those task types (domains) cover guides (`covers.skills`) as well as
capabilities, with each guide or capability belonging to at most one domain, and adds
optional `manifest.routines`: plugin-declared recurring work born in one of their domains.
Entering a domain makes the Host discard lower-model work and restart on the domain's tier.
See [docs/manifest.md](docs/manifest.md#task-types-and-power-tiers) and
[docs/manifest.md](docs/manifest.md#routines).

## Building a plugin

Start with the [plugin authoring guide](docs/plugin-authoring/README.md).

## Install

```bash
uv add nutria-plugin==0.17.0
```

## Scaffold and validate

```bash
nutria-plugin new my-workspace-plugin --name "My Workspace Plugin"
nutria-plugin validate my-workspace-plugin
nutria-plugin pack my-workspace-plugin --output my-workspace-plugin-0.1.0.zip
```

The generated directory contains `plugin.json`, component directories for
connections, skills, context documents, specs and hooks, plus an optional
settings schema and assets.

## Minimal schema 6.0 manifest

```json
{
  "schema_version": "6.0",
  "id": "my-workspace-plugin",
  "name": "My Workspace Plugin",
  "version": "0.1.0",
  "description": "Connects Nutria to an authoritative workspace.",
  "author": "Your Name",
  "runtime_types": ["declarative_api"],
  "required_secrets": ["API_KEY"],
  "remote_endpoints": ["https://api.myworkspace.com"],
  "capabilities": [{
    "id": "workspace.search",
    "title": "Search workspace",
    "description": "Read matching workspace resources.",
    "domains": ["products"],
    "effect": "read",
    "effect_scope": "world",
    "tool": "search_workspace",
    "connection_id": "workspace",
    "requirements": {
      "authority": "read",
      "audience": ["team_internal"],
      "task_context": "optional"
    },
    "exposure": "model",
    "produces": [{
      "result_path": ".items",
      "resource_type": "workspace.item",
      "output_name": "items",
      "data_class": "non_personal",
      "many": true
    }]
  }],
  "world_providers": [{
    "id": "workspace",
    "title": "Workspace",
    "description": "Authoritative workspace resources.",
    "connection_id": "workspace",
    "resource_types": [{
      "id": "workspace.item",
      "title": "Workspace item",
      "description": "One stable workspace item.",
      "identity_fields": ["id"],
      "search_capability": "workspace.search"
    }]
  }]
}
```

Every capability must declare `requirements` and `exposure`. `task_context`
defaults to `optional`; hosts resolve and may promote it to `required` when the
capability consumes or produces task-owned resources such as `task`, `artifact`,
or `prepared_action`. Host/admin-only capabilities also require a safe
`non_callable_reason`. Every connection referenced by a capability must be
represented by a matching world provider.

For customer messages, use a host-owned `reviewable_actions` contract. Do not
create plugin draft tables or native saved-draft tools. See
[`docs/reviewable-actions.md`](docs/reviewable-actions.md).

## Python API

```python
from pathlib import Path
from nutria_plugin import PluginManifest, pack_plugin, validate_plugin_dir

manifest = PluginManifest.from_file(Path("plugin.json"))
errors = validate_plugin_dir(Path("."))
archive = pack_plugin(Path("."), Path("dist/plugin.zip"))
```

### Validate MCP results against declared outputs

Manifest validation checks the descriptor itself. Protocol-level plugin tests
must also validate the payload Nutria receives after MCP transport:

```python
from nutria_plugin import validate_capability_result

payload = validate_capability_result(
    capability,
    structured_content=call_result.structuredContent,
    text_content=call_result.content[0].text,
)
```

This normalizes FastMCP's scalar JSON envelope and raises
`MCPResultContractError` when a declared path such as `.items` does not
materialize. It does not execute the tool and should be used in a bounded,
fixture-backed or read-only MCP integration test.

The package exports the strict manifest, capability, provider, reviewable-action,
UNIX operator-profile, entry, health-facts, session-facts, admin extension/flow, account runtime,
connection-health, bundle, packaging, and signing models/functions documented in
[`docs/python-api.md`](docs/python-api.md).

## Bundle and security rules

- `plugin.json` is required at the ZIP root.
- Paths are relative; traversal, symlinks, hidden paths, and disallowed file
  extensions are rejected.
- Maximum compressed bundle size is 20 MB and decompressed size is bounded.
- Secrets are configured after installation and never stored in the bundle.
- Remote endpoints are checked for unsafe local/private targets.
- Database-backed plugins bind user/model values as SQL parameters.

Supported runtime types are `remote_mcp`, `declarative_api`, `openapi_bridge`,
and `soap_bridge`.

## License

MIT
