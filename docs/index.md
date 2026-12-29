# nutria-plugin SDK documentation

Developer reference for SDK `0.17.0` and manifest schema `6.0`.

| Document | Purpose |
|---|---|
| [plugin-authoring/](plugin-authoring/README.md) | Start here: end-to-end guide, plugin inventory and briefs |
| [quickstart.md](quickstart.md) | Build a strict schema 6.0 plugin |
| [migration-6.0.md](migration-6.0.md) | Migrate a 5.0 plugin to 6.0 |
| [manifest.md](manifest.md) | Manifest, capability, and provider contracts |
| [capability-authoring.md](capability-authoring.md) | Effect scope, completion, operation facts, data classes, PreparedActions, families, validation errors |
| [capability-families.md](capability-families.md) | Domain tree, family data format, `implements`, validator and `shipping@1` |
| [outside-audience.md](outside-audience.md) | Capabilities offered to an outside audience, scoped to the conversation contact |
| [reviewable-actions.md](reviewable-actions.md) | Host-owned drafts and external delivery |
| [unix-operator.md](unix-operator.md) | UNIX server operator profiles, independent layers, entries, health facts and session facts |
| [python-api.md](python-api.md) | Public Python API |
| [connection-types.md](connection-types.md) | Supported runtime/connection types |
| [skill-format.md](skill-format.md) | Skill frontmatter and authoring |
| [admin-extensions.md](admin-extensions.md) | Host-rendered admin views |
| [admin-flows.md](admin-flows.md) | Host-rendered operator flows |
| [security.md](security.md) | Signing, ZIP safety, endpoints, and secrets |
| [cli.md](cli.md) | CLI commands |

A plugin bundle can contain connections, skills, context documents, hooks,
settings, specs, and declarative admin assets. Its schema 6.0 manifest must also
declare at least one typed capability and world provider. Older schemas are not
loaded or migrated.
