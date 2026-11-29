# Security — Signing, Trust, and ZIP Safety

This document describes the behavior implemented by SDK 0.8.0. Host-specific behavior is labelled with
`Host:`.

## Plugin signing

Signing places an ECDSA P-256 signature in `plugin.json`. The SDK serializes the manifest as JSON with sorted keys,
no optional whitespace and ASCII escaping, omits the `signature` field from the signed payload, hashes with SHA-256,
and stores the DER signature as hex. The SDK does not specify RFC 6979 or promise identical signature bytes across
signing runs. The signature covers the manifest payload; it is not a signature over every ZIP entry.

Generate a key pair:

```bash
nutria-plugin keygen --out my-publisher-key
# Private key: my-publisher-key.pem
# Public key:  my-publisher-key.pub.pem
```

Sign a manifest in-place, or sign while packing:

```bash
nutria-plugin sign plugin.json --key my-publisher-key.pem
nutria-plugin pack . --key my-publisher-key.pem --output my-plugin-0.1.0.zip
```

The trusted public keys are configured through `NUTRIA_PLUGIN_TRUSTED_KEYS`, a JSON array of PEM strings. A malformed
value raises an error. The SDK's `SignatureStatus` values are:

| Status | Meaning |
|---|---|
| `VERIFIED` | Signature matches at least one configured trusted key. |
| `MISSING` | No signature is present, or no trusted keys are configured. |
| `INVALID` | The signature is malformed or matches none of the configured trusted keys. |

The Host also has `UNVERIFIABLE` for a present signature when no trusted keys are configured. Its current install
policy records signature results and continues in warn-only mode, including for invalid signatures
(`Host:src/personas/plugins/signing.py`, `Host:src/personas/plugins/service.py`).

## ZIP contents and limits

The SDK allowlist is defined in `src/nutria_plugin/bundle.py`:

```text
.json .md .txt .html .htm .png .jpg .jpeg .gif .svg .ico .xml .wsdl .yaml .yml
```

Files with no extension are allowed. `.py` files are allowed under `mcp_server/` for `remote_mcp` bundles. Other
extensions are rejected, including `.pdf`, `.xsd` and `.csv` in SDK 0.8.0. The packer skips root requirements files
and `mcp_server/requirements.txt`; the ZIP does not install dependencies.

The bundle validator rejects absolute ZIP paths, paths containing `..`, hidden files or directories, and content
over these limits:

| Limit | Value |
|---|---:|
| Compressed ZIP size | 20 MB |
| Total uncompressed size | 100 MB |

The packer skips hidden source paths and rejects included source symlinks. The bundle loader also checks that a ZIP
containing `mcp_server/*.py` declares the `remote_mcp` runtime (`src/nutria_plugin/packaging.py`,
`src/nutria_plugin/bundle.py`).

## Secrets

`required_secrets` and `optional_secrets` contain secret names, never values. Do not put credentials in manifests,
connection files, skills, context documents, fixtures, logs, or tool results. In the Host, declared values are
provided to the packaged server as environment variables; see `Host:src/personas/plugins/runtime_env.py`. Keep
operator-editable, non-secret values in `settings.schema.json`. A `ConnectionHealth` report carries no secrets
either: `detail`, `human_action` and `facts` may reach the model and the admin UI.

## Remote endpoint validation

The SDK requires `remote_endpoints` to be absolute HTTP or HTTPS URLs. It rejects `localhost`,
`localhost.localdomain`, and IP literals that are loopback, private, link-local or reserved. It does not resolve DNS
hostnames during manifest validation (`src/nutria_plugin/manifest.py::PluginManifest`).

## Dependencies

The plugin ZIP contains files; it does not install Python packages. Imports must be available in the Host runtime.
Check the current dependency list in `Host:pyproject.toml` before using a package; `zeep` is not listed there. A new
Host dependency needs an owner-approved Host change. Keep plugin build dependencies in the plugin's own project and
lock file, outside the ZIP.

## Local state and database access

Keep local plugin state under `plugin_state_dir(...)`: the Host's `NUTRIA_PLUGIN_STATE_DIR` when it is
set, otherwise the plugin's own `mcp_server/.state/` default. Do not derive it from the installed package
or the working directory. Ignore `.state/` in Git and never package its contents. Use bound SQL
parameters for every user- or model-controlled value:

```python
row = conn.execute(
    "SELECT * FROM messages WHERE id = ?",
    (message_id,),
).fetchone()
```

Keep dynamic SQL fragments in code-owned constants and bind all values separately. Do not interpolate inputs into
SQL with f-strings, `%` formatting, `.format()`, or concatenation. Use `sqlite3` for small local caches; use a reviewed
database layer when migrations, relationships or shared persistence justify it.
