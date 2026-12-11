# Operator server profiles and session facts

SDK 0.13.0 implements ADR-0022 (level 2 by UNIX layers). It replaces the 0.12 path/operation
operator schema — declared domain paths, closed operations, exact command catalogues and typed
placeholders — which never reached a production install and was removed without a compatibility
shim. A plugin declares one or more **server profiles** in `operator_profiles`; the Host freezes a
profile fingerprint in the store grant and copies the typed `SessionFacts` of each close into the
entry register. The SDK validates declarations and facts; it never parses a command, classifies a
path or executes anything. The server's UNIX users, groups, ACLs, sudoers and OpenSSH certificates
remain the authority.

Contents:

1. [Boundary](#1-boundary)
2. [Layers](#2-layers)
3. [Manifest block](#3-manifest-block)
4. [Profile fields](#4-profile-fields)
5. [Settings slots and binding](#5-settings-slots-and-binding)
6. [Paths](#6-paths)
7. [Smoke checks](#7-smoke-checks)
8. [Session facts](#8-session-facts)
9. [Runtime error codes](#9-runtime-error-codes)
10. [Validation helpers and conformance vectors](#10-validation-helpers-and-conformance-vectors)
11. [Plugin checklist](#11-plugin-checklist)

## 1. Boundary

The profile describes **what the owner is approving**, not what an individual Task may do:

| Layer | Owner | Stored as |
|---|---|---|
| What Nutria could ever do on this server | the person who grants | the installed profile plus the store grant's layers |
| What this Task may do | the Host / the approving person | an operator entry opened from an elevation or an autonomous grant, for one layer and one window |
| What the machine really allows | the server | `nutria-<agent>-ro`, `-rw`, `-ops`, `-root`, ACLs, sudoers, certificates |

The plugin must:

- open every entry as exactly one layer user, with an OpenSSH user certificate (one principal =
  that user, key id = entry ref) that expires at the entry window end;
- bound every runtime path to the application root with `operator_absolute_path` before touching
  it, and otherwise let the kernel decide;
- run any command line as the layer user (there is no command catalogue to validate against);
- report the typed session facts at close, even when verification is `mismatch` or `unavailable`;
- report provider refusals as the stable codes in [section 9](#9-runtime-error-codes).

The plugin must not decide whether a command or a path is sensible, treat a profile field as an
authorization, or write a Host approval. The Host never sends a model-chosen UNIX user.

## 2. Layers

`OperatorLayer` is an `IntEnum`: `0 observe`, `1 work`, `2 services`, `3 administration`. Its
`.label` and `operator_layer_name(layer)` give the plain name; `normalize_operator_layer` accepts
an int, a numeric string or a name.

| Layer | User per agent | What the system lets it do |
|---|---|---|
| 0 observe | `nutria-<agent>-ro` | read the application tree (`r-X` ACL), read logs, run any binary as itself, its own read-only database account; writes only in its home/`/tmp` |
| 1 work | `nutria-<agent>-rw` | the application's power: member of the application group, `umask 002`, setgid + default ACLs keep what it creates owned by the application group |
| 2 services | `nutria-<agent>-ops` | layer 1 plus group ownership of the service configuration and sudo to validate/reload only the profile's `layer2_services` |
| 3 administration | `nutria-<agent>-root` | `sudo ALL`; emergency only, short window, disk snapshot at open |

Delete is not a separate mode: a layer deletes what its identity can delete, and recoverability
(git commit at close, database dump at open, automatic rollback of files) is the answer to
mistakes. Default entry windows: layers 0/1 up to 2 h, layer 2 up to 1 h, layer 3 up to 30 min —
a profile may never declare a larger maximum (see `layer_configs`).

## 3. Manifest block

`operator_profiles` is optional; a manifest without it validates exactly as before. The complete
sample is `tests/fixtures/manifest_0_13_wordpress_server.json` (a test fixture, not a shipped
plugin).

```json
{
  "operator_profiles": [
    {
      "id": "wordpress-server",
      "domain_ref": "content.wordpress",
      "transports": ["ssh", "ssm"],
      "application_kind": "wordpress",
      "application_user": "www-data",
      "application_group": "www-data",
      "application_root": "/var/www/wordpress",
      "bulk_paths": ["wp-content/uploads", "wp-content/cache"],
      "database": {"kind": "mariadb", "name": "wordpress"},
      "layer2_services": ["nginx", "php8.2-fpm"],
      "smoke_checks": [
        {"id": "home-status", "kind": "url_status",
         "url": "https://nutrivip.example/", "expected_codes": [200, 301, 302]},
        {"id": "php-fatal", "kind": "log_no_new_pattern",
         "path": "wp-content/debug.log", "pattern": "PHP Fatal error"},
        {"id": "php-fpm", "kind": "service_active", "service": "php8.2-fpm"}
      ],
      "supported_layers": [0, 1],
      "layer_configs": [
        {"layer": 0, "cpu_quota": "50%", "memory_max": "512M", "tasks_max": 128,
         "window_default_seconds": 1800, "window_max_seconds": 7200},
        {"layer": 1, "cpu_quota": "100%", "memory_max": "1G", "tasks_max": 512,
         "window_default_seconds": 3600, "window_max_seconds": 7200}
      ],
      "roles": {
        "open": "wp.session.open", "read": "wp.theme.read", "write": "wp.theme.write",
        "exec": "wp.operator.exec", "close": "wp.session.close",
        "rollback": "wp.session.rollback", "reconcile": "wp.operator.status",
        "status": "wp.operator.status"
      }
    }
  ]
}
```

## 4. Profile fields

`src/nutria_plugin/operator.py::OperatorProfile` (`extra: forbid`).

| Field | Contract |
|---|---|
| `id` | stable profile id, `^[a-z][a-z0-9-]{0,63}$`; unique in the manifest |
| `domain_ref` | the business domain of the changes: a known root or a provider subdomain |
| `transports` | one or more of `ssh`, `ssm`; the Host never branches on the value |
| `application_kind` | `wordpress`, `odoo` or `generic` |
| `application_user` / `application_group` | UNIX names of the application (e.g. `www-data`, `odoo`) |
| `application_root` | absolute, canonical POSIX path of the application root |
| `settings_slots` | optional closed slots filled by `bind_operator_profile` (section 5) |
| `bulk_paths` | git-excluded bulk paths inside the root (uploads, caches); validated and normalised to root-relative paths |
| `database` | `OperatorDatabase` `{kind, name}`: kind `mariadb`/`mysql`/`postgresql`/`none`; `name` is required unless kind is `none`, and forbidden for `none` |
| `layer2_services` | systemd services whose configuration layer 2 owns and may validate/reload |
| `smoke_checks` | declared checks run at close (section 7) |
| `supported_layers` | the layers this profile supports, e.g. `[0, 1]`; each at most once |
| `layer_configs` | per-layer `OperatorLayerConfig` (below); a supported layer without an entry uses SDK defaults |
| `roles` | the fixed role map to capabilities that must exist in the same manifest |

`OperatorLayerConfig` carries `layer`, `cpu_quota` (a systemd `CPUQuota`, e.g. `50%` or
`infinity`), `memory_max` (a systemd `MemoryMax`, e.g. `512M`), `tasks_max` (1–1,000,000) and
`window_default_seconds`/`window_max_seconds`. A window maximum above the layer ceiling
(0/1: 7200 s, 2: 3600 s, 3: 1800 s) or a default above its maximum is
`OPERATOR_PROFILE_INVALID_LAYER_WINDOW`. A config for a layer the profile does not support is
`OPERATOR_PROFILE_LAYER_CONFIG_UNSUPPORTED`.

`OperatorProfile.fingerprint()` returns the canonical SHA-256 of the declared profile; the Host
stores it in the grant and any change makes the grant stale until re-approved.
`profile.supported_layers`/`profile.supports_layer(layer)` and `profile.layer_config(layer)`
(explicit config or SDK default) are the runtime accessors.

## 5. Settings slots and binding

A profile that ships as a shape template declares `settings_slots` and keeps neutral, valid values
for the fields those slots cover. The one binding boundary is:

```python
from nutria_plugin import bind_operator_profile, bound_fingerprint, structural_fingerprint

bound = bind_operator_profile(profile, {
    "application_root": "/var/www/wordpress",
    "application_user": "www-data",
    "application_group": "www-data",
    "database_name": "nutrivip_wp",
    "site_urls": ["https://nutrivip.es/", "https://nutrivip.es/tienda/"],
    "service": "php8.5-fpm",
    "log_path": "/var/log/php8.5-fpm.log",  # or None to disable the log check
})
assert structural_fingerprint(profile) == structural_fingerprint(bound)
assert bound_fingerprint(profile) != bound_fingerprint(bound)
```

| Slot | Effect |
|---|---|
| `application_root` | replaces `application_root`; bulk paths stay root-relative |
| `application_user` / `application_group` | replaces the application user/group |
| `database_name` | fills `database.name` (invalid for kind `none`) |
| `site_urls` | requires exactly one `url_status` template and expands it into one check per URL, preserving expected codes; ids derive from the URL path (`home-status`, `tienda-status`, ...) |
| `service` | fills every `service_active.service` |
| `log_path` | fills every `log_no_new_pattern.path`; `None` removes those checks |

A missing slot is `OPERATOR_PROFILE_BINDING_MISSING:<slot>`; a malformed value or a bound profile
that fails the normal rules is `OPERATOR_PROFILE_BINDING_INVALID:<detail>`.
`structural_fingerprint()` is the grant comparison: it replaces every declared slot value with a
stable marker (and collapses the URL list to one marker with the same expected codes), so editing a
store value does not look like a new profile. `bound_fingerprint()` is the plain profile hash.

## 6. Paths

`application_root` must be absolute, non-root, canonical and free of traversal. Bulk paths are
relative to it or absolute inside it; the SDK rejects empty segments, `.`/`..`, backslashes,
duplicates (after normalisation, so a relative and an absolute spelling of the same path collide)
and any path outside the root. At runtime use `operator_absolute_path(application_root, path)` —
it raises `OperatorPathError` with `OPERATOR_PATH_MALFORMED`, `OPERATOR_PATH_TRAVERSAL` or
`OPERATOR_PATH_OUTSIDE_APPLICATION_ROOT` — and `operator_path_within` for the boolean form. There
are no declared domain paths and no per-path operations any more: inside the root, the layer
user's UNIX permissions are the whole permission model.

## 7. Smoke checks

Cheap facts the plugin runs after close (and again after an automatic rollback), discriminated by
`kind`:

| Kind | Fields | Passes when |
|---|---|---|
| `url_status` | `url`, `expected_codes` | one origin URL answers one of the declared HTTP codes |
| `log_no_new_pattern` | `path`, `pattern` | the log has no new match of the pattern since the baseline; `path` may be root-relative or absolute anywhere the layer user can read it |
| `service_active` | `service` | the service is active |

`url_status.url` is an absolute `http`/`https` URL with no credentials; `expected_codes` holds
1–10 distinct HTTP status codes. Smoke checks feed `SessionVerification`: any `mismatch` makes the
overall state `mismatch`; otherwise any `unavailable` check (or none at all) makes it
`unavailable`; only all-verified checks make it `verified`.

## 8. Session facts

`SessionFacts` is the typed close receipt, returned at `operation_facts.session_facts` (the
`provider_receipt.session_facts` form is also accepted and lifted into the typed field; different
facts in both places are `SESSION_FACTS_CONFLICT`).

| Field | Contract |
|---|---|
| `entry_ref` | the entry this receipt belongs to |
| `files` | `created`/`modified`/`deleted` counts, each at least 0 |
| `diff_artifact_ref` / `diff_sha256` | the restricted diff artifact and its hash; travel together |
| `commit_sha` / `previous_commit` | the entry's own commit and its parent; travel together |
| `db_backup_ref` / `db_backup_sha256` | the database dump taken at open (layer 1+) and its hash; travel together |
| `claimed_paths` | how many paths the entry claimed |
| `verification` | overall `state` plus one `check_id`/`state`/`detail` result per smoke check |
| `rollback` | `commit_sha`, `of_entry_ref`, `automatic` |
| `reconciliation_ref` | the lookup handle for an accepted command |

Helpers: `check_session_facts(payload)`, `parse_session_facts(payload)` (raises
`SessionFactsError` with stable `SESSION_FACTS_*` violations) and
`extract_session_facts(tool_result)`.

## 9. Runtime error codes

Stable strings, exported as constants and in `OPERATOR_ERROR_CODES`:

| Code | When |
|---|---|
| `OPERATOR_FILE_CLAIMED` | another open entry holds the atomic claim on this path |
| `OPERATOR_DOMAIN_DIRTY` | uncommitted changes nobody claims were found at open |
| `OPERATOR_ROLLBACK_CONFLICT` | a later commit touched the rollback target; the revert does not apply cleanly |
| `OPERATOR_EXTERNAL_ORIGIN` | the Task traces back to an external actor or event |
| `OPERATOR_GRANT_EXCEEDED` | the server grants more than the approved profile |
| `OPERATOR_NOT_GRANTED` | no active grant covers this store, agent, server, profile or layer |
| `OPERATOR_LAYER_NOT_GRANTED` | the grant or the profile does not allow this layer for this entry |
| `OPERATOR_ENTRY_EXPIRED` | the entry window ended before the operation |
| `OPERATOR_CERTIFICATE_EXPIRED` | the entry's OpenSSH certificate has expired |
| `OPERATOR_ENTRY_REVOKED` | a person revoked the entry; the next call is refused |

Report a refusal before any effect. When an effect may have happened, report uncertain facts with
a `reconciliation_ref` instead of raising.

## 10. Validation helpers and conformance vectors

| Helper | Purpose |
|---|---|
| `check_operator_profile(profile, capabilities=...)` | stable `OPERATOR_PROFILE_*` violations |
| `check_operator_profiles(profiles, capabilities=...)` | the whole manifest list, including duplicate ids |
| `assert_operator_profiles(...)` | raises `OperatorProfileError` with `.violations` |
| `bind_operator_profile(profile, settings)` | fill declared settings slots and re-validate |
| `structural_fingerprint`, `bound_fingerprint` | structure-only and effective profile hashes |
| `normalize_operator_layer`, `operator_layer_name` | int/name layer handling |
| `operator_absolute_path`, `operator_path_within` | runtime path containment |
| `check_session_facts`, `parse_session_facts`, `extract_session_facts` | typed close facts |

Shared cases both sides run: `OPERATOR_PROFILE_CONFORMANCE_VECTORS` (valid profile, layer names,
duplicate layers/transports/services/smoke ids, window ceilings, unsupported layer configs, bulk
traversal/outside/duplicate, relative root, incoherent database, unknown/public roles, unused
slots, an external log path), `OPERATOR_PATH_CONFORMANCE_VECTORS` and
`SESSION_FACTS_CONFORMANCE_VECTORS`. `tests/fixtures/manifest_0_13_wordpress_server.json` is a
complete sample manifest; do not ship it as a plugin.

## 11. Plugin checklist

1. Run `check_operator_profiles(manifest["operator_profiles"], capabilities=...)`; it must
   return `[]`.
2. Run `check_prepared_preview` for the elevation preview and `assert_server_receipt_bindings`
   for every host-controlled tool.
3. Resolve the entry's layer from the grant/profile (`supports_layer`); refuse others with
   `OPERATOR_LAYER_NOT_GRANTED`.
4. Validate every runtime path with `operator_absolute_path`; never invent a path allowlist —
   the layer user's kernel permissions decide.
5. Run commands as the layer user through the entry's certificate; bound output and time, and
   use the accepted + reconcile path for long commands (ADR-0021 §11).
6. At close, return `SessionFacts` with real counts, the diff artifact and hash, both commits,
   the database backup receipt, the per-check verification and the reconciliation reference when
   a command was accepted.
7. Test the server's over-grant refusal (`OPERATOR_GRANT_EXCEEDED`), an expired certificate, a
   second entry on a claimed path (`OPERATOR_FILE_CLAIMED`) and a dirty open
   (`OPERATOR_DOMAIN_DIRTY`).
8. Keep command output out of model-visible text except through the Host's terminal PII policy;
   the register keeps the encrypted raw output.
