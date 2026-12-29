# UNIX server operator profiles, entries and health facts

SDK 0.17.0 implements the approved generic UNIX server operator contract (ADR-0025) inside
manifest schema `6.0`. A plugin declares one or more **server profiles** in `operator_profiles`;
the SDK validates declarations, entries, health facts and session facts, and never executes a
command or decides what a UNIX identity may do. The Host freezes the bound destination in the
grant and entry; the server's users, groups, ACLs, sudoers and OpenSSH certificates remain the
authority.

Contents:

1. [Boundary](#1-boundary)
2. [Independent layers](#2-independent-layers)
3. [Manifest block](#3-manifest-block)
4. [Profile fields](#4-profile-fields)
5. [Settings slots and binding](#5-settings-slots-and-binding)
6. [Paths and utilities without a workspace](#6-paths-and-utilities-without-a-workspace)
7. [Smoke checks](#7-smoke-checks)
8. [Entries and duration](#8-entries-and-duration)
9. [Operator health facts](#9-operator-health-facts)
10. [Session facts](#10-session-facts)
11. [Runtime error codes](#11-runtime-error-codes)
12. [Validation helpers and conformance vectors](#12-validation-helpers-and-conformance-vectors)
13. [Plugin checklist](#13-plugin-checklist)

## 1. Boundary

The profile describes **what the owner is approving**, not what an individual Task may do:

| Layer of authority | Owner | Stored as |
|---|---|---|
| What Nutria could ever do on this UNIX server | the person who grants | the installed profile plus the store grant's layers |
| What this Task may do | the Host / the approving person | an operator entry opened for one independent layer template and one window |
| What the machine really allows | the server | the effective UNIX identity, groups, ACLs, sudoers and certificates |

One provider account maps to one UNIX identity. Existing accounts and managed
installations are both supported independently of whether the route is direct SSH or an SSH tunnel
through SSM.

## 2. Independent layers

`OperatorLayer` is an `IntEnum`: `0 observe`, `1 work`, `2 services`, `3 administration`. Its
`.label` and `operator_layer_name(layer)` give the plain name; `normalize_operator_layer` accepts
an int, a numeric string or a name.

Layers are **independent identity templates, never cumulative levels of power**. Their numbers
and names imply no inheritance:

- Choose any subset in `supported_layers`, for example `[2]`, without declaring 0 or 1.
- Actual access comes from the chosen UNIX identity, its groups, ACLs and delegated privileges.
- A writable identity cannot satisfy a read-only grant by relabeling its layer.
- Keep emergency administration short and explicitly approved; every layer has its own ceiling.

Default entry windows: layers 0/1 up to 2 h, layer 2 up to 1 h, layer 3 up to 30 min. A profile
may never declare a maximum above the layer's hard ceiling in `layer_configs`.

## 3. Manifest block

`operator_profiles` is optional; a manifest without it validates exactly as before. The complete
sample is `tests/fixtures/manifest_0_17_unix_server.json` (a test fixture, not a shipped plugin).
It uses domain `external.unix`, profile id `unix-server` and `supported_layers: [0, 1, 2, 3]`.

```json
{
  "operator_profiles": [
    {
      "id": "unix-server",
      "domain_ref": "external.unix",
      "transports": ["ssh", "ssm"],
      "workspace_root": null,
      "layer2_services": ["sshd", "cron"],
      "smoke_checks": [
        {"id": "home-status", "kind": "url_status",
         "url": "https://server.example/", "expected_codes": [200, 301, 302]},
        {"id": "auth-log", "kind": "log_no_new_pattern",
         "path": "/var/log/auth.log", "pattern": "Failed password"},
        {"id": "sshd", "kind": "service_active", "service": "sshd"}
      ],
      "supported_layers": [0, 1, 2, 3],
      "layer_configs": [
        {"layer": 0, "cpu_quota": "50%", "memory_max": "512M", "tasks_max": 128,
         "window_default_seconds": 1800, "window_max_seconds": 7200},
        {"layer": 1, "cpu_quota": "100%", "memory_max": "1G", "tasks_max": 512,
         "window_default_seconds": 3600, "window_max_seconds": 7200},
        {"layer": 2, "cpu_quota": "150%", "memory_max": "1G", "tasks_max": 512,
         "window_default_seconds": 1800, "window_max_seconds": 3600},
        {"layer": 3, "cpu_quota": "200%", "memory_max": "2G", "tasks_max": 1024,
         "window_default_seconds": 900, "window_max_seconds": 1800}
      ],
      "roles": {
        "open": "unix.session.open", "read": "unix.files.read", "write": "unix.files.write",
        "exec": "unix.shell.exec", "close": "unix.session.close",
        "rollback": "unix.session.rollback", "reconcile": "unix.server.status",
        "status": "unix.server.status"
      }
    }
  ]
}
```

The same profile may declare a workspace root when the server hosts files that should be
anchored:

```json
{
  "id": "unix-server",
  "domain_ref": "external.unix",
  "transports": ["ssh", "ssm"],
  "workspace_root": "/srv/site",
  "bulk_paths": ["uploads", "cache"],
  "layer2_services": ["sshd"],
  "supported_layers": [0, 1, 2, 3],
  "roles": {"open": "unix.session.open", "read": "unix.files.read", "write": "unix.files.write",
            "exec": "unix.shell.exec", "close": "unix.session.close",
            "rollback": "unix.session.rollback", "reconcile": "unix.server.status",
            "status": "unix.server.status"}
}
```

## 4. Profile fields

`src/nutria_plugin/operator.py::OperatorProfile` (`extra: forbid`).

| Field | Contract |
|---|---|
| `id` | stable profile id, `^[a-z][a-z0-9-]{0,63}$`; unique in the manifest (sample: `unix-server`) |
| `domain_ref` | the business domain of the changes: a known root or a provider subdomain (sample: `external.unix`) |
| `transports` | one or more of `ssh`, `ssm`; the Host never branches on the value |
| `workspace_root` | optional absolute non-root canonical POSIX path, or `null`/omitted for a utility without a workspace |
| `settings_slots` | optional closed slots filled by `bind_operator_profile` (section 5) |
| `bulk_paths` | optional git-excluded bulk paths relative to or inside `workspace_root`; requires a workspace and normalises to root-relative paths |
| `layer2_services` | services whose configuration layer 2 owns and may validate/reload |
| `smoke_checks` | optional declared typed checks run at close (section 7) |
| `supported_layers` | the independent layers this profile supports, e.g. `[0, 1, 2, 3]`; each at most once |
| `layer_configs` | per-layer `OperatorLayerConfig`; a supported layer without an entry uses SDK defaults |
| `roles` | the fixed role map (`open`, `read`, `write`, `exec`, `close`, `rollback`, `reconcile`, `status`) and optional `list`, `delete`, `elevate` and `revoke` bindings to capability ids in the same manifest |

`OperatorLayerConfig` carries `layer`, `cpu_quota` (a systemd `CPUQuota`, e.g. `50%` or
`infinity`), `memory_max` (a systemd `MemoryMax`, e.g. `512M`), `tasks_max` (1–1,000,000) and
`window_default_seconds`/`window_max_seconds`. A window maximum above the layer ceiling
(0/1: 7200 s, 2: 3600 s, 3: 1800 s) or a default above its maximum is
`OPERATOR_PROFILE_INVALID_LAYER_WINDOW`. A config for a layer the profile does not support is
`OPERATOR_PROFILE_LAYER_CONFIG_UNSUPPORTED`. Each layer is checked independently; no cumulative
order is required.

`OperatorProfile.fingerprint()` returns the canonical SHA-256 of the declared profile; the Host
stores it in the grant and any change makes the grant stale until re-approved.
`profile.supported_layers`/`profile.supports_layer(layer)`, `profile.layer_config(layer)` and
`profile.window_seconds(layer, requested)` are the runtime accessors.

## 5. Settings slots and binding

Only four settings slots exist: `workspace_root`, `site_urls`, `service` and `log_path`. A profile
that ships as a shape template declares `settings_slots` and keeps neutral, valid values for the
fields those slots cover. The one binding boundary is:

```python
from nutria_plugin import bind_operator_profile, bound_fingerprint, structural_fingerprint

bound = bind_operator_profile(profile, {
    "workspace_root": "/srv/site",          # absolute non-root path, or None for no workspace
    "site_urls": ["https://example.test/", "https://example.test/shop/"],
    "service": "sshd",
    "log_path": "/var/log/auth.log",        # or None to disable the log check
})
assert structural_fingerprint(profile) == structural_fingerprint(bound)
assert bound_fingerprint(profile) != bound_fingerprint(bound)
```

| Slot | Effect |
|---|---|
| `workspace_root` | replaces `workspace_root` (absolute non-root path, or `None` for a utility without a workspace); bulk paths stay root-relative and require a root when non-empty |
| `site_urls` | requires exactly one `url_status` template and expands it into one check per URL, preserving expected codes; ids derive from the URL path (`home-status`, `shop-status`, ...) |
| `service` | fills every `service_active.service` |
| `log_path` | fills every `log_no_new_pattern.path`; `None` removes those checks |

A missing slot is `OPERATOR_PROFILE_BINDING_MISSING:<slot>`; a malformed value or a bound profile
that fails the normal rules is `OPERATOR_PROFILE_BINDING_INVALID:<detail>`.
`structural_fingerprint()` is the grant comparison: it replaces every declared slot value with a
stable marker (and collapses the URL list to one marker with the same expected codes), so editing
a store value does not look like a new profile. `bound_fingerprint()` is the plain profile hash.

## 6. Paths and utilities without a workspace

`workspace_root` is optional. When present it must be absolute, non-root (`/` rejected),
canonical and free of traversal. Bulk paths are relative to it or absolute inside it; the SDK
rejects empty segments, `.`/`..`, backslashes, duplicates after normalisation (so relative and
absolute spellings collide) and any path outside the root. Non-empty bulk paths require a
`workspace_root`.

Utilities with no workspace declare `workspace_root: null` (or omit it) and no bulk paths. They
use shell and files as the selected UNIX identity and make no global changes.

At runtime use `operator_absolute_path(workspace_root, path)` — it raises `OperatorPathError` with
`OPERATOR_PATH_MALFORMED`, `OPERATOR_PATH_TRAVERSAL` or `OPERATOR_PATH_OUTSIDE_WORKSPACE_ROOT` —
and `operator_path_within` for the boolean form. Inside a workspace, the layer identity's UNIX
permissions, not a path allowlist, are the permission model.

## 7. Smoke checks

Cheap optional facts the plugin runs after close (and again after an automatic rollback),
discriminated by `kind`:

| Kind | Fields | Passes when |
|---|---|---|
| `url_status` | `url`, `expected_codes` | one origin URL answers one of the declared HTTP codes |
| `log_no_new_pattern` | `path`, `pattern` | the log has no new match of the pattern since the baseline; `path` may be root-relative or absolute anywhere the layer user can read it |
| `service_active` | `service` | the service is active |

`url_status.url` is an absolute `http(s)` URL with no credentials; `expected_codes` holds 1–10
distinct HTTP status codes. Smoke checks feed `SessionVerification`: any `mismatch` makes the
overall state `mismatch`; otherwise any `unavailable` check (or none at all) makes it
`unavailable`; only all-verified checks make it `verified`. Smoke checks are optional; a utility
without a website, git repository, SQL database or PHP may declare none.

## 8. Entries and duration

`src/nutria_plugin/operator.py::OperatorEntry` (`extra: forbid`) is one time-limited entry:

| Field | Source | Contract |
|---|---|---|
| `server_ref` | request | stable server reference |
| `profile_id` | request | declared profile id |
| `layer` | request | one independent layer template: int/name `0..3` |
| `justification` | request | non-empty bounded text (1–2,000 characters) |
| `window_seconds` | request (optional int) | requested duration in seconds; omitted uses the profile layer default |
| `host` | Host frozen | exact destination host |
| `bound_fingerprint` | Host frozen | SHA-256 binding the exact destination, pinned key and route, effective identity/user/layer and policy |
| `expires_at` | Host frozen | timezone-aware datetime, normalised to UTC |
| `workspace_root` | optional | bound absolute non-root workspace root, or `null` |
| `domain_ref` | optional | bound business domain |

The requested duration stays consistent from model input through approval, execution and expiry:
`window_seconds` is a positive integer no greater than the layer hard ceiling, and
`profile.window_seconds(layer, window_seconds)` / `entry.effective_window_seconds(profile)`
resolve it against the profile's layer default and declared maximum. Changing identity or
destination requires its own permission check. Expiry and revocation block new work. Close and
reconciliation remain so outstanding effects stay visible.

`check_operator_entry(entry, profile=...)` returns stable `OPERATOR_ENTRY_*` codes and
`parse_operator_entry(value)` validates a model, mapping or JSON object text.

## 9. Operator health facts

The Host starts one provider account per UNIX identity. The health tool reports the typed
`src/nutria_plugin/operator.py::OperatorHealthFacts` (`extra: forbid`):

| Field | Contract |
|---|---|
| `profile_id` | declared profile id |
| `server_ref` | stable server reference |
| `host` | exact destination host |
| `user` | effective UNIX user name for this account/identity |
| `layer` | independent layer template (`0..3` or name) |
| `connection_mode` | `existing` or `managed` (`OperatorConnectionMode`) |
| `workspace_root` | nullable absolute non-root workspace root |
| `bound_fingerprint` | SHA-256 binding the exact destination including pinned key and route, effective identity/user/layer and policy |
| `structural_fingerprint` | SHA-256 of the profile structure independent of settings values |
| `guarantees` | list of strings naming the guarantees the installation can verify |

System-specific facilities such as systemd and auditd belong to the plugin's compatibility
checks; surface unavailable guarantees and refuse an affected operation when a policy requires
one. `parse_operator_health_facts(value)` validates a model, mapping or JSON object text;
malformed input raises `OperatorHealthFactsError`.

## 10. Session facts

`SessionFacts` is the typed close receipt, returned at `operation_facts.session_facts` (the
`provider_receipt.session_facts` form is also accepted and lifted into the typed field; different
facts in both places are `SESSION_FACTS_CONFLICT`).

| Field | Contract |
|---|---|
| `entry_ref` | the entry this receipt belongs to |
| `files` | `created`/`modified`/`deleted` counts, each at least 0 |
| `diff_artifact_ref` / `diff_sha256` | the restricted diff artifact and its hash; travel together |
| `commit_sha` / `previous_commit` | the entry's own commit and its parent; travel together |
| `claimed_paths` | how many paths the entry claimed |
| `verification` | overall `state` plus one `check_id`/`state`/`detail` result per smoke check |
| `rollback` | `commit_sha`, `of_entry_ref`, `automatic` |
| `reconciliation_ref` | the lookup handle for an accepted command |

Git history, file backups, snapshots, database dumps and checks are optional mechanisms chosen
for the environment, not required SDK fields. Report what was verified, what could be restored
and what remains unknown: a file revert covers only attributed changes and cannot certify
reversal of shell commands or database changes. Keep auditing for every entry.

Helpers: `check_session_facts(payload)`, `parse_session_facts(payload)` (raises
`SessionFactsError` with stable `SESSION_FACTS_*` violations) and
`extract_session_facts(tool_result)`.

## 11. Runtime error codes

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

## 12. Validation helpers and conformance vectors

| Helper | Purpose |
|---|---|
| `check_operator_profile(profile, capabilities=...)` | stable `OPERATOR_PROFILE_*` violations |
| `check_operator_profiles(profiles, capabilities=...)` | the whole manifest list, including duplicate ids |
| `assert_operator_profiles(...)` | raises `OperatorProfileError` with `.violations` |
| `bind_operator_profile(profile, settings)` | fill declared settings slots and re-validate |
| `structural_fingerprint`, `bound_fingerprint` | structure-only and effective profile hashes |
| `normalize_operator_layer`, `operator_layer_name` | int/name layer handling |
| `operator_absolute_path`, `operator_path_within` | runtime path containment |
| `operator_window_seconds`, `entry.effective_window_seconds` | profile-aware entry duration |
| `check_operator_entry`, `parse_operator_entry` | typed entry validation |
| `check_operator_health_facts`, `parse_operator_health_facts` | typed account health facts |
| `check_session_facts`, `parse_session_facts`, `extract_session_facts` | typed close facts |

Shared cases both sides run: `OPERATOR_PROFILE_CONFORMANCE_VECTORS`,
`OPERATOR_PATH_CONFORMANCE_VECTORS`, `OPERATOR_ENTRY_CONFORMANCE_VECTORS`,
`OPERATOR_HEALTH_FACTS_CONFORMANCE_VECTORS` and `SESSION_FACTS_CONFORMANCE_VECTORS`.
`tests/fixtures/manifest_0_17_unix_server.json` is a complete sample manifest; do not ship it as
a plugin.

## 13. Plugin checklist

1. Run `check_operator_profiles(manifest["operator_profiles"], capabilities=...)`; it must
   return `[]`.
2. Run `check_prepared_preview` for the elevation preview and `assert_server_receipt_bindings`
   for every host-controlled tool.
3. Resolve the entry's layer from the grant/profile (`supports_layer`); refuse others with
   `OPERATOR_LAYER_NOT_GRANTED`. Layers are independent; never infer one from another.
4. Validate every runtime workspace path with `operator_absolute_path`; for a utility without a
   workspace, act as its UNIX identity and make no global changes.
5. Resolve and enforce the entry duration (`window_seconds`, profile defaults and maximums)
   consistently through approval, execution and expiry.
6. Run commands as the entry's UNIX identity through the entry's certificate; bound output and
   time, and use the accepted + reconcile path for long commands.
7. At close, return `SessionFacts` with real counts, the diff artifact and hash, both commits,
   the per-check verification and the reconciliation reference when a command was accepted.
8. Report account health with `OperatorHealthFacts`: one provider account per UNIX identity,
   `connection_mode` `existing` or `managed`, the optional `workspace_root`, both fingerprints
   and only guarantees that can actually be verified.
9. Test the server's over-grant refusal (`OPERATOR_GRANT_EXCEEDED`), an expired certificate, a
   second entry on a claimed path (`OPERATOR_FILE_CLAIMED`), a dirty open
   (`OPERATOR_DOMAIN_DIRTY`) and an unsupported layer.
10. Keep command output out of model-visible text except through the Host's terminal PII policy;
    the register keeps the encrypted raw output.
