# Operator profiles and session facts

SDK 0.12.0 added the level-2 server-operator contract; 0.12.1 adds settings slots, the root marker, the external-log check and the two fingerprints of ADR-0021 (row 4.2), additively inside
manifest schema `6.0`. A plugin declares one or more `operator_profiles`; the Host freezes a profile
fingerprint in the store grant and copies the typed `SessionFacts` of each close into the entry
register. The SDK validates declarations and facts; it never parses a command, classifies a path or
executes anything. The server's Unix users, ACLs, sticky bits and exact sudoers remain the authority.

Contents:

1. [Boundary](#1-boundary)
2. [Manifest block](#2-manifest-block)
3. [Profile fields](#3-profile-fields)
4. [Paths and the domain root](#4-paths-and-the-domain-root)
5. [Onboarding rules](#5-onboarding-rules)
6. [Commands and typed placeholders](#6-commands-and-typed-placeholders)
7. [Smoke checks](#7-smoke-checks)
8. [Git baseline, excludes and claims](#8-git-baseline-excludes-and-claims)
9. [Role map](#9-role-map)
10. [Session facts](#10-session-facts)
11. [Runtime error codes](#11-runtime-error-codes)
12. [Validation helpers and conformance vectors](#12-validation-helpers-and-conformance-vectors)
13. [Plugin checklist](#13-plugin-checklist)

## 1. Boundary

The profile describes **what the owner is approving**, not what an individual Task may do:

| Layer | Owner | Stored as |
|---|---|---|
| What Nutria could ever do on this server | the person who grants | the installed profile plus the store grant's operation set |
| What this Task may do | the Host / the approving person | an operator entry opened from an elevation or an autonomous grant |
| What the machine really allows | the server | `nutria-<agent>-ro`, `-rw`, `-rwd`, directory modes, ACLs, sudoers |

The plugin must:

- refuse a runtime path outside `domain_root` or outside the declared domain paths;
- render only declared commands with declared typed placeholders, never a shell string;
- report the typed session facts at close, even when verification is `mismatch` or `unavailable`;
- report provider refusals as the stable codes in [section 11](#11-runtime-error-codes), never as a
  successful close.

The plugin must not decide whether a command is sensible, treat a profile path as an authorization,
or write a Host approval. The Host never sends a model-chosen Unix user or account reference.

## 2. Manifest block

`operator_profiles` is optional; a manifest without it validates exactly as in 0.11.0.

```json
{
  "operator_profiles": [
    {
      "id": "wp-child-theme",
      "domain_ref": "content.wordpress",
      "transports": ["ssh"],
      "domain_root": "/var/www/nutrivip",
      "domain_paths": [
        {
          "path": "wp-content/themes/nutrivip-child",
          "operations": ["read", "create", "edit", "delete", "exec"],
          "sticky": true
        }
      ],
      "disposable_paths": ["wp-content/themes/nutrivip-child/.cache"],
      "onboarding": {"owner": "www-data", "group": "www-data"},
      "commands": [
        {
          "id": "git-revert",
          "argv": ["git", "-C", "{domain}", "revert", "--no-edit", "{commit}"],
          "placeholders": [
            {"name": "domain", "type": "domain_root"},
            {"name": "commit", "type": "commit_sha"}
          ],
          "mode": "rw",
          "completion_basis": "verified_readback"
        }
      ],
      "smoke_checks": [
        {
          "id": "home-status",
          "kind": "url_status",
          "url": "https://nutrivip.example/",
          "expected_codes": [200, 301, 302]
        },
        {
          "id": "php-fatal",
          "kind": "log_no_new_pattern",
          "path": "wp-content/debug.log",
          "pattern": "PHP Fatal error"
        },
        {
          "id": "php-fpm",
          "kind": "service_active",
          "service": "php8.2-fpm"
        }
      ],
      "git": {
        "baseline": "HEAD",
        "excludes": [".nutria", "wp-content/themes/nutrivip-child/.cache"]
      },
      "claims_dir": ".nutria/claims",
      "roles": {
        "open": "wp.session.open",
        "read": "wp.theme.read",
        "write": "wp.theme.write",
        "delete": "wp.theme.delete",
        "exec": "wp.operator.exec",
        "close": "wp.session.close",
        "rollback": "wp.session.rollback",
        "reconcile": "wp.operator.status",
        "status": "wp.operator.status"
      }
    }
  ]
}
```

The complete sample is `tests/fixtures/manifest_0_12_wp_child_theme.json`. It is a **test fixture**,
not a shipped plugin; a real plugin declares its own profile and role capabilities. `wp-child-theme`
is an example id, not a reserved name.

## 3. Profile fields

`src/nutria_plugin/operator.py::OperatorProfile`.

| Field | Contract |
|---|---|
| `operator_profiles[].id` | stable profile id, `^[a-z][a-z0-9-]{0,63}$`; unique in the manifest |
| `operator_profiles[].domain_ref` | the business domain of the changes: a known root or a provider subdomain (`content.wordpress`, `erp`) |
| `operator_profiles[].transports` | one or more of `ssh`, `ssm`; the Host never branches on the value |
| `operator_profiles[].domain_root` | absolute POSIX path that bounds every declared and runtime path |
| `operator_profiles[].settings_slots` | optional closed slots filled by `bind_operator_profile`: `domain_root`, `owner`, `group`, `site_urls`, `service`, `external_log` |
| `operator_profiles[].domain_paths` | at least one `path` with closed `operations`; see section 4 |
| `operator_profiles[].disposable_paths` | caches and temporaries where `-rw` may delete freely; each must be inside a domain path |
| `operator_profiles[].onboarding` | `owner` and optional `group` the onboarding script applies |
| `operator_profiles[].commands` | exact commands; see section 6 |
| `operator_profiles[].smoke_checks` | checks used by automatic rollback; see section 7 |
| `operator_profiles[].git` | `baseline` ref and `excludes`; see section 8 |
| `operator_profiles[].claims_dir` | per-file claims directory, default `.nutria/claims`; inside the domain and excluded from git |
| `operator_profiles[].roles` | the fixed role map; see section 9 |

`OperatorProfile.fingerprint()` returns the canonical SHA-256 of the declared profile. The Host
stores it in the grant; any profile change produces a new fingerprint and the grant becomes stale
until a person re-approves it. Do not reorder or reformat a profile expecting the same fingerprint:
only field values and enum values are canonicalised.

### Settings slots and binding

A profile that ships as a shape template declares `settings_slots` and keeps neutral, valid values
for the fields those slots cover. The one binding boundary is:

```python
from nutria_plugin import bind_operator_profile, bound_fingerprint, structural_fingerprint

bound = bind_operator_profile(profile, {
    "domain_root": "/var/www/wordpress/wp-content/themes/qoe-nutrivip",
    "owner": "www-data",
    "group": "www-data",
    "site_urls": ["https://nutrivip.es/", "https://nutrivip.es/tienda/"],
    "service": "php8.5-fpm",
    "external_log": "/var/log/php8.5-fpm.log",  # or None
})
assert structural_fingerprint(profile) == structural_fingerprint(bound)
assert bound_fingerprint(profile) != bound_fingerprint(bound)
```

The helper re-validates the bound result with the normal `OperatorProfile` model. A missing slot is
`OPERATOR_PROFILE_BINDING_MISSING:<slot>`; a malformed value or a bound profile that fails the
normal rules is `OPERATOR_PROFILE_BINDING_INVALID:<detail>`. Callers never need `model_construct`
or a validator bypass.

| Slot | Effect |
|---|---|
| `domain_root` | replaces `domain_root`; every relative declaration follows it |
| `owner`, `group` | replaces `onboarding.owner` / `onboarding.group` |
| `site_urls` | requires exactly one `url_status` template and expands it into one check per URL, preserving the template's position and expected codes; ids are derived from the URL path (`home-status`, `tienda-status`, ...) |
| `service` | fills every `service_active.service` |
| `external_log` | fills every `external_log_tail.path`; `None` removes those checks (an internal log can use `log_no_new_pattern`) |

`structural_fingerprint()` is the grant comparison: it replaces every declared slot value with a
stable marker (and collapses the configured URL list to one marker with the same expected codes),
so editing a store value does not look like a new profile. `bound_fingerprint()` is the plain
profile hash including the bound values. For a grant, compute the structural fingerprint from the
**declared/unbound** profile; report the bound fingerprint separately as the effective settings
version.

## 4. Paths and the domain root

`OperatorDomainPath` declares one path and its **closed** operation vocabulary:

| Operation | Meaning |
|---|---|
| `read` | read files and directories |
| `create` | create files or directories |
| `edit` | modify existing files |
| `delete` | delete or rename |
| `exec` | run one of the profile's exact commands in this path |

`operations` must not repeat a value. A profile that declares `exec` must declare at least one
command.

`path` may be relative to `domain_root` or absolute inside it. The SDK rejects:

- an empty path, a double slash, a trailing control character or a backslash;
- `.` or `..` segments (`OPERATOR_PROFILE_PATH_TRAVERSAL`), even when the result would still be
  inside the domain;
- an absolute path outside `domain_root` (`OPERATOR_PROFILE_PATH_OUTSIDE_DOMAIN`), including a
  sibling whose name starts with the same text (`/var/www/site-other` is not inside `/var/www/site`);
- a duplicate path or a duplicate operation.

A declaration may mean the domain root itself with the explicit marker
`{"path": "/", "root": true}`. `"/"` is only a declaration marker: `operator_absolute_path` still
rejects it at runtime, so an agent value cannot turn into the configured root. Use
`operator_declared_path(domain_root, domain_path)` for declarations; it resolves a `root=True` path
to `domain_root` and every other declaration through `operator_absolute_path`. A `"/"` path without
`root: true`, or `root: true` with any other path, is `OPERATOR_PROFILE_ROOT_PATH_INVALID`.

`domain_root` itself must be absolute, non-root, canonical and free of traversal. Relative paths
resolve against it. Use `operator_absolute_path(domain_root, path)` at runtime; it raises
`OperatorPathError` with `OPERATOR_PATH_MALFORMED`, `OPERATOR_PATH_TRAVERSAL` or
`OPERATOR_PATH_OUTSIDE_DOMAIN`. `operator_path_within(domain_root, path)` is the boolean form.

`disposable_paths` are not additional domain paths: each must be strictly inside one declared domain
path, and must not contain, equal or sit inside `claims_dir`. Those directories are where the server
may let `-rw` delete without asking; the claims directory is never disposable.

## 5. Onboarding rules

`onboarding.owner` is the Unix user that owns the theme/addons files after adoption (for example
`www-data`). `onboarding.group` is optional. Both use a lowercase Unix name pattern and are data for
the plugin's onboarding script; the Host stores opaque account refs and never builds a user name.

`OperatorDomainPath.sticky` tells the script to apply the sticky bit to that directory. The profile
declares the rule; the script and the server enforce it. `OperatorProfile.sticky_paths()` returns the
declared paths for a generator or a test. Disposable directories are deliberately **not** sticky: the
script leaves them without the bit so `-rw` may delete freely there.

The three agent users are filesystem facts, not manifest data: `nutria-<agent>-ro`,
`nutria-<agent>-rw` and, only when the grant includes `delete`, `nutria-<agent>-rwd`. The Host chooses
the user from the open entry; the model never chooses `ro`, `rw` or `rwd`.

## 6. Commands and typed placeholders

`OperatorCommand` is one **exact** command the server's sudoers grants:

| Field | Contract |
|---|---|
| `commands[].id` | stable command id, `^[a-z][a-z0-9-]{0,63}$`; unique in the profile |
| `commands[].argv` | one to 64 argv elements; the executable is a literal, never a placeholder |
| `commands[].placeholders` | declared typed placeholders; every declaration is used and every use is declared |
| `commands[].mode` | `ro`, `rw` or `rwd`: the maximum Unix user mode the command needs |
| `commands[].completion_basis` | `provider_outcome`, `confirmed_mutation`, `verified_readback`, `delivery_confirmation` or `prepared_action` |

`argv` is an array, never a shell string. The SDK rejects shell metacharacters in the literal parts
(`;`, `|`, `&`, `$`, backtick, `<`, `>`, parentheses, backslash, `*`, `?`, `[`, `]`, newlines), an
unbalanced or malformed brace, an unknown placeholder, an unused declaration, a duplicate
declaration and a placeholder as `argv[0]`. Do not add a shell wrapper.

Placeholder types are closed:

| Type | Value |
|---|---|
| `domain_root` | the profile's `domain_root`; not supplied by the caller |
| `domain_path` | a path that must resolve inside `domain_root`; rendered as an absolute path |
| `text` | printable text up to 4096 characters; one argv element, never split |
| `identifier` | `^[a-z][a-z0-9_.-]{0,63}$` |
| `git_ref` | a safe git ref: no leading `-`, no `..`, no `@{` |
| `commit_sha` | lowercase git object id, 7 to 64 hex characters |
| `integer` | 1 to 18 decimal digits |

Use `render_operator_argv(command, values, domain_root=...)` to produce the exact argv. It raises
`OperatorCommandError` with `OPERATOR_COMMAND_MISSING_VALUE`, `OPERATOR_COMMAND_UNKNOWN_VALUE` or
`OPERATOR_COMMAND_INVALID_VALUE`; messages name the command and placeholder, never the value.

Command completion follows the existing vocabulary:

- a `ro` command must use `provider_outcome`;
- `rw` and `rwd` commands may use `provider_outcome`, `confirmed_mutation`, `verified_readback` or
  `delivery_confirmation`, but not `prepared_action` (a command executes; it is not a preview);
- the close capability itself declares `completion.basis: "verified_readback"`, so a close is
  `completed` only when verification is `verified`.

## 7. Smoke checks

Smoke checks are cheap facts the plugin runs after close (and again after an automatic rollback).
They are discriminated by `kind`:

| Kind | Fields | Passes when |
|---|---|---|
| `url_status` | `url`, `expected_codes` | one origin URL answers one of the declared HTTP codes |
| `log_no_new_pattern` | `path`, `pattern` | the log has no new match of the pattern since the baseline |
| `external_log_tail` | `path`, `pattern`, `helper_command`, `window_bytes` | the external log has no new match since the baseline, read through one fixed helper |
| `service_active` | `service` | the service is active |

`url_status.url` is an absolute `http` or `https` URL with no credentials. `expected_codes` contains
1 to 10 distinct HTTP status codes. `log_no_new_pattern.path` must resolve inside `domain_root` (it
need not be inside a domain path; a debug log is often outside the theme). `pattern` is a non-empty
text up to 500 characters with no control characters. `service_active.service` uses a systemd-style
unit pattern.

`external_log_tail` is for an exact log file **outside** the domain. `path` must be absolute,
canonical and outside `domain_root`; a path inside the domain is
`OPERATOR_PROFILE_EXTERNAL_LOG_INSIDE_DOMAIN`. `helper_command` names a declared `ro` command with
no placeholders; the helper itself hard-codes the file and the tail window, so it accepts no path,
offset or line count from the agent. `window_bytes` is 1 KiB to 16 MiB (default 1 MiB). The plugin
does the baseline comparison from the helper's size and tail. A missing helper command or a helper
with placeholders/non-`ro` mode is `OPERATOR_PROFILE_EXTERNAL_LOG_HELPER`.

Smoke checks feed `SessionVerification`: a single `mismatch` makes the overall state `mismatch`; with
no mismatch, any `unavailable` check (or no checks at all) makes it `unavailable`; only all-verified
checks make it `verified`. The profile may declare no checks; close then reports `unavailable` and
the Host keeps the entry open rather than calling it done.

## 8. Git baseline, excludes and claims

`git.baseline` is the ref recorded at open (default `HEAD`); it must be a safe git ref.
`git.excludes` are paths inside `domain_root` that the entry never commits. The SDK rejects an
exclude outside the domain and an exclude that is equal to or an ancestor of a declared domain path:
that would make the entry's own changes uncommittable. An exclude inside a domain path is valid (a
compiled cache, for example).

`claims_dir` is the per-file claim directory. It must be strictly inside `domain_root`, must not
overlap a disposable path, and **must be covered by a git exclude**. The sample uses `.nutria` as
the exclude and `.nutria/claims` as the directory.

The plugin uses atomic `mkdir`/`O_EXCL` claims and `flock` around git critical sections. Each entry
commits only its own claimed paths (`git commit -- <paths>`), so one agent's commit never carries a
colleague's work. Unclaimed uncommitted changes at open are reported as `OPERATOR_DOMAIN_DIRTY` with
their paths; they are never attributed to the entry.

## 9. Role map

`roles` has exactly these keys; every value is a capability id that must exist in the same manifest:

| Role | Capability shape |
|---|---|
| `open` | opens the entry from the grant or the approved elevation |
| `read` | reads files or entry state |
| `write` | creates and edits |
| `delete` | deletes; the grant must include `delete` separately |
| `exec` | runs a declared command id |
| `close` | commits the entry's paths, returns the diff and verification |
| `rollback` | reverts the entry's own commit |
| `reconcile` | looks up an accepted command by `reconciliation_ref` |
| `status` | reads the entry state |

A capability may serve more than one role (the sample uses `wp.operator.status` for `status` and
`reconcile`). The SDK rejects an unknown id (`OPERATOR_PROFILE_ROLE_UNKNOWN_CAPABILITY`) and a role
capability offered to `public_customer` (`OPERATOR_PROFILE_ROLE_PUBLIC_AUDIENCE`): level 2 is
internal-only. The Host needs an active grant before it projects any of these capabilities.

## 10. Session facts

`SessionFacts` is the typed close receipt. A plugin returns it at
`operation_facts.session_facts`; the alternate `operation_facts.provider_receipt.session_facts` is
also accepted, and so is a `provider_receipt` that is itself the typed object (it carries
`entry_ref` and `verification`). `OperationFacts` lifts the receipt form into the typed field. Do not
duplicate different facts in both places: a difference is `SESSION_FACTS_CONFLICT`.

| Field | Contract |
|---|---|
| `session_facts.entry_ref` | the entry this receipt belongs to |
| `session_facts.files` | `created`, `modified`, `deleted` counts, each at least 0 |
| `session_facts.diff_artifact_ref` | the restricted diff artifact; paths live in the artifact |
| `session_facts.diff_sha256` | SHA-256 of the artifact; travels with the reference |
| `session_facts.commit_sha` | the entry's own commit |
| `session_facts.previous_commit` | the parent commit; the rollback handle |
| `session_facts.claimed_paths` | how many paths the entry claimed |
| `session_facts.verification` | `state` (`verified`, `mismatch`, `unavailable`) and `checks` |
| `session_facts.rollback` | `commit_sha`, `of_entry_ref`, `automatic` |
| `session_facts.reconciliation_ref` | the lookup handle for an accepted command |

Each `verification.checks[]` entry has `check_id`, `state` and optional model-safe `detail`. Check ids
must be unique, and the overall state must match the rule in section 7. A `verified` state with no
check results is incoherent, and so is a `mismatch` with no mismatched check.

`rollback` reports a rollback **entry**: its own commit is `rollback.commit_sha` and also the
entry's `commit_sha`; `of_entry_ref` names the entry whose commit was reverted; `automatic` says
whether the grant's `auto_rollback` decided it. A rollback fact without a commit, or with a commit
different from the entry's commit, is rejected.

`diff_artifact_ref`/`diff_sha256` and `commit_sha`/`previous_commit` are pairs; one without the
other is rejected. A close that does not commit (for example an accepted command still running) may
omit both, but it still reports verification and its reconciliation reference.

Helpers:

```python
from nutria_plugin import (
    SessionFacts, check_session_facts, extract_session_facts, parse_session_facts,
)

violations = check_session_facts(payload)          # [] when the facts conform
facts = parse_session_facts(payload)               # raises SessionFactsError with .violations
facts = extract_session_facts(tool_result)         # structured result / operation_facts / receipt
```

`SessionFactsError.code` is `SESSION_FACTS_MALFORMED`; `violations` carries every stable code. The
Host classifies the close with the existing receipt classifier; with
`completion.basis: "verified_readback"`, a mismatch is `uncertain` and the entry stays open.

## 11. Runtime error codes

These are facts a plugin reports when it refuses or cannot complete an operation. They are stable
strings, exported as constants and in `OPERATOR_ERROR_CODES`.

| Code | When |
|---|---|
| `OPERATOR_FILE_CLAIMED` | another open entry holds the atomic claim on this path |
| `OPERATOR_DOMAIN_DIRTY` | uncommitted changes nobody claims were found at open |
| `OPERATOR_ROLLBACK_CONFLICT` | a later commit touched the rollback target; the revert does not apply cleanly |
| `OPERATOR_EXTERNAL_ORIGIN` | the Task traces back to an external actor or event |
| `OPERATOR_GRANT_EXCEEDED` | the server grants more than the approved profile or operation set |
| `OPERATOR_NOT_GRANTED` | no active grant covers this store, agent, server, profile or operation |
| `OPERATOR_ENTRY_EXPIRED` | the entry window ended before the operation |
| `OPERATOR_ENTRY_REVOKED` | a person revoked the entry; the next call is refused |

Report a refusal before any effect. When a provider call may have left the machine, report uncertain
facts with a `reconciliation_ref` instead of raising.

## 12. Validation helpers and conformance vectors

`src/nutria_plugin/operator.py` is one generic mechanism:

| Helper | Purpose |
|---|---|
| `check_operator_profile(profile, capabilities=...)` | stable `OPERATOR_PROFILE_*` violations |
| `check_operator_profiles(profiles, capabilities=...)` | the whole manifest list, including duplicate ids |
| `assert_operator_profiles(...)` | raises `OperatorProfileError` with `.violations` |
| `bind_operator_profile(profile, settings)` | fill declared settings slots and re-validate |
| `structural_fingerprint`, `bound_fingerprint` | structure-only and effective profile hashes |
| `render_operator_argv(...)` | exact argv with typed placeholders |
| `operator_absolute_path`, `operator_path_within` | runtime path containment |
| `operator_declared_path` | declared paths, including the explicit root marker |
| `check_session_facts`, `parse_session_facts`, `extract_session_facts` | typed close facts |

Shared cases both sides run:

- `OPERATOR_PROFILE_CONFORMANCE_VECTORS`: valid profile, duplicate command ids, shell metacharacters,
  unknown and unused placeholders, traversal, an absolute path outside the domain, the explicit root
  marker and its missing flag, an external log inside the domain or without a fixed helper, a
  disposable path outside a domain path, claims not excluded, an exclude covering a domain path,
  unknown/public role capabilities, read-only completion basis, `exec` without commands, an unused
  settings slot and duplicate smoke ids.
- `OPERATOR_PATH_CONFORMANCE_VECTORS`: relative and absolute paths, traversal, outside paths,
  prefix lookalikes, empty paths, double slashes and backslashes.
- `SESSION_FACTS_CONFORMANCE_VECTORS`: verified close, accepted command with reconciliation, an
  incomplete diff or commit pair, incoherent verification, duplicate checks, rollback facts and
  malformed fields.

`tests/fixtures/manifest_0_12_wp_child_theme.json` is a complete sample manifest with the
`wp-child-theme` profile and its role capabilities. Use it as a shape reference; do not ship it as a
plugin.

## 13. Plugin checklist

1. Run `check_operator_profiles(manifest["operator_profiles"], capabilities=...)` over the real
   manifest; it must return `[]`.
2. Run `check_prepared_preview` for the elevation preview and `assert_server_receipt_bindings` for
   every host-controlled tool.
3. Validate every runtime path with `operator_absolute_path` before reading, writing, deleting or
   rendering a `domain_path` placeholder.
4. Render every command with `render_operator_argv`; never join argv into a shell string and never
   accept a command id that is not in the profile.
5. At close, return `SessionFacts` with real counts, the diff artifact and hash, both commits, the
   per-check verification and the reconciliation reference when a command was accepted.
6. Test the server's over-grant refusal: `OPERATOR_GRANT_EXCEEDED` before any effect.
7. Test a second entry on a claimed path (`OPERATOR_FILE_CLAIMED`) and a dirty open
   (`OPERATOR_DOMAIN_DIRTY`).
8. Test rollback conflict (`OPERATOR_ROLLBACK_CONFLICT`) and the automatic rollback path with a
   deliberately failing smoke check.
9. Keep command output out of model-visible text except through the Host's terminal PII policy; the
   register keeps the encrypted raw output.
