# Contributing

## Checks

```bash
uv run --extra dev pytest
uv run --extra dev ruff check src tests
```

## SDK changes must update the plugin authoring guide

[docs/plugin-authoring/](docs/plugin-authoring/README.md) is what a developer with no earlier context
follows to build a plugin. In the same change as any SDK change:

1. Update the affected sections of the guide, and the briefs that depend on them.
2. When releasing a version: re-read the changelog entry against the guide, check the `Host:` facts the
   change touches, then update the "Last verified against SDK x.y.z" line.

`tests/test_authoring_guide_drift.py` fails when the guide cites an SDK path, name, manifest field or
CLI command that no longer exists, omits a contract field, enum value or command, or states another
version. It cannot see changed behaviour behind an unchanged name, or changes in the Host and plugin
repositories: those need a reader.

If the test reports a name that belongs to the Host, a plugin or a vendor, add it to `EXTERNAL_NAMES`
in the test, or cite a path with the `Host:`, `MRW:` or `plugin:` prefix.
