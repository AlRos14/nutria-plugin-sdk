# CLI Reference

Run `nutria-plugin` from the environment that has the SDK version pinned by the plugin project. The CLI is defined in
`src/nutria_plugin/cli.py`; source validation and packing are implemented in `src/nutria_plugin/packaging.py`.

## `nutria-plugin new`

Create a starter plugin directory:

```bash
nutria-plugin new <id> [--name <display-name>] [--dir <target-dir>]
```

`id` is required. `--name` defaults to the ID; `--dir` defaults to a directory named after the ID. The scaffold
contains a schema 6.0 manifest and creates the component directories. Its starter manifest declares
`declarative_api`; for a packaged MCP plugin, change `runtime_types` and add the server and connection file. The
scaffold command fails if the target directory already exists.

## `nutria-plugin validate`

Validate a source directory without producing a ZIP:

```bash
nutria-plugin validate [<dir>]
```

The directory defaults to `.`. Validation checks `plugin.json`, declared admin schema assets, every skill
covered by a task type (`skills/<name>/SKILL.md`, including its frontmatter `name`), source symlinks and
allowed file extensions. It does not require a connection file or any skill that no task type covers. It also
does not parse the frontmatter of uncovered skill files; `nutria-plugin pack` validates every skill file in
the resulting bundle.

Exit code `0` means no errors were found; `1` means validation failed.

## `nutria-plugin pack`

Validate source files and write a plugin ZIP:

```bash
nutria-plugin pack [<dir>] [--output <path>] [--key <pem-file>]
```

The directory defaults to `.`. Without `--output`, the ZIP is named `<plugin-id>-<version>.zip` in the current
directory. `--output` also has the short form `-o`. `--key` signs the manifest before packing and updates
`plugin.json` in the source directory.

The packer excludes hidden paths, bytecode caches, developer directories (`docs/`, `tests/`, `.github/`, and examples),
root build files and ZIP files. It also excludes root requirements files and `mcp_server/requirements.txt`, and rejects
source symlinks or disallowed extensions. It also checks that every skill covered by a task type exists with matching
frontmatter. The archive is written with DEFLATE compression and then checked by the bundle validator, including its
manifest, paths, size, extensions and skill frontmatter. Pack outside the source tree when the ZIP would otherwise be
included in a later build.

## `nutria-plugin sign`

Sign a manifest in-place:

```bash
nutria-plugin sign [<manifest>] --key <pem-file>
```

The manifest defaults to `plugin.json`. `--key` is required. Signing changes the manifest; it does not create a ZIP.

## `nutria-plugin keygen`

Generate an ECDSA P-256 key pair:

```bash
nutria-plugin keygen [--out <stem>]
```

The output stem defaults to `nutria-plugin`. The command writes `<stem>.pem` and `<stem>.pub.pem`; the resolved output
path must be within the current working directory. Keep the private key out of Git.

## `nutria-plugin migrate`

Migrate a schema 5.0 manifest to 6.0 and print items that need review:

```bash
nutria-plugin migrate [<manifest>]
```

The manifest defaults to `plugin.json`. The command edits that file and removes its old signature. Review the output
and sign again if needed. Only schema 5.0 manifests can be migrated by this command.

## Exit codes

| Code | Meaning |
|---:|---|
| `0` | Command succeeded. |
| `1` | Validation, signing, packaging, or other command error. |
| `2` | CLI usage error reported by `argparse`. |
