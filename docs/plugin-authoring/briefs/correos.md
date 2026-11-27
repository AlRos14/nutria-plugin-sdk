# Brief: Correos shipping plugin

Written 2026-11-27 for a session with no memory of earlier work. Read first:
[the authoring guide](../README.md) (especially sections 5, 6 and 14),
in `/home/alejandro/Proyectos/nutralia-shipping/`: `AGENTS.md`, `README.md`,
`nutralia-shipping/docs/operations.md`, `nutralia-shipping/docs/capabilities.md` and
`nutralia-shipping/docs/governance.md`; and the MRW plugin as the model.

## Goal

A Nutria plugin for Correos (Spain's postal service): track, preregister, label and cancel parcels.

## Decisions already recorded

- One Nutria plugin **per carrier** (`nutralia-shipping/docs/product-boundaries.md`). Do not add Correos
  to `mrw-shipping`.
- WooCommerce is the functional reference, Odoo the contrast. Shared semantics live in
  `nutralia-shipping/contracts/`; declare adoption in `shipping-source.json` (keep it out of the ZIP
  root: the Host rejects unknown root files, so put it under `docs/` or remove it from the package).
- That catalogue authorises **no** Correos traffic or credential change.
- Unknown results are reconciled, never blindly recreated. Delivered means every parcel delivered.

## Repository

New: `/home/alejandro/Proyectos/correos-shipping-plugin`, branch `feat/initial`, plugin id
`correos-shipping`, connection id `correos`. No push, publication or install without the owner.

## Existing implementations (read-only reference)

- `woocommerce-mrw-integration/includes/class-correos-api-service.php` and
  `class-correos-trackpub-service.php` (check `git status`: the catalogue notes uncommitted changes).
- `odoo-shipping-shipment-delivery/services/correos.py` and `odoo-shipping-shipment-delivery/tests/test_correos_service.py`.
- `nutralia-shipping/contracts/woo-odoo/correos.json`.

## Capability scope

| Capability | Effect | Approval | Receipt / basis |
|---|---|---|---|
| `correos.connection.read` | read (non-mutating probe) | no | — |
| `correos.shipments.status` (Trackpub) | read | no | — |
| `correos.shipments.read` (preregistration data per package code) | read | no | — |
| `correos.labels.read` | read | no | — |
| `correos.operations.inspect` (local ledger) | read | no | — |
| `correos.shipments.create` (preregister) | external_write | prepared | `correos.shipment.created` / `confirmed_mutation` |
| `correos.shipments.cancel` | external_write | prepared | `correos.shipment.cancelled` / `verified_readback`, `targets: all_requested` |

Later, only if asked: modify a preregistration, pickup points or offices (could be public), collections.

Domains: `orders` or `external`; there is no `correos` domain (adding one needs an SDK and Host release:
ask the owner). Resource types: `correos.shipment`, `correos.label`.

Audience: internal only. Tracking for `public_customer` is allowed by the SDK only if the output holds no
personal data and takes no personal input; a tracking number is not proof of identity. Default: not
public; propose it separately with the exact fields.

## What the existing code does (observed 2026-11-27; verify every item against the official Correos documentation before use)

| Item | Observed |
|---|---|
| Preregistration base | production `https://api1.correos.es/admissions/preregister/api/v1`; pre-production `https://api1.correospre.es/admissions/preregister/api/v1` |
| Identity (token) | production `https://apioauthcid.correos.es/Api/Authorize/Token`. **Pre-production differs between sources**: Python uses `apioauthcidpre.correos.es`, PHP uses `apioauthcid.correospre.es`. Resolve this first |
| Token request | form-encoded client credentials, scope `AP3 LBS RCG` |
| API headers | `Authorization: Bearer …` plus `client_id` and `client_secret` of a developer-portal application (a second credential pair) |
| Operations | `POST delivery` (create), `POST delivery/package` (read), `PUT delivery/package` (modify), `POST delivery/annulment`, `POST delivery/annulment/expedition` |
| Labels | `POST …/support/labels/api/v1/labels/print` returning base64 PDF; A4 or labeller layout |
| Tracking | production `https://api1.correos.es/support/trackpub/api/v2/search/<code>`, own credentials; no pre-production URL seen |
| Products | `PADXA`, `PAFXB`, `PAAXD`, `PAGXC` with delivery methods and weight/size limits in the Odoo service |
| Countries | ES and PT only; Portuguese postcode cut to four digits; Spanish postcode must match the province code |
| Create response | HTTP success may carry validation errors; success requires package codes |
| Cancellation | request, then read the packages back (up to three attempts) to prove it; cancelling by expedition code cannot be verified without package codes |
| Connection probe | read of a sentinel code; 4xx other than 401/403 counts as reachable |
| Not supported there | cash on delivery |

Unknown, to verify against the official docs: onboarding and contract requirements; rate limits; token
lifetime; whether create accepts any idempotency or unique client reference; **how to find a shipment
after a create timeout** (reading needs package codes: this decides the reconciliation design; if there
is no way, the plugin must report uncertain and send the operator to the Correos portal); cancellation
time limits; tracking event codes and which one means delivered; label retention; changes to these APIs.

## Design requirements

- One normaliser for preview and execution; preview echoes supplied arguments (`""`, `null`, `[]`).
- Weight and dimensions are asked for, never invented or reused. Units are converted once
  (existing code sends grams and millimetres: verify).
- Sender data and contract numbers are settings or secrets; consumed ones are bound in the state
  fingerprint, so a settings change invalidates pending previews.
- Environment setting `pre`/`production`, shown in every preview summary; default `pre`.
- Local ledger claimed before create; put the action key into a client reference if the API has one.
- Create returns shipment code and all package codes in `provider_receipt` and targets.
- Cancel: per-package targets; partial cancellation stays partial.
- Labels: the MRW plugin returns only availability, and no way for a plugin to hand a PDF to the Host was
  verified. **Check how the Host can receive a file** (artifacts) before promising downloads; do not put
  base64 PDFs into tool results. Never store labels permanently by default.
- Never fall back from Correos to another carrier.

Secrets: `CORREOS_IDENTITY_CLIENT_ID`, `CORREOS_IDENTITY_CLIENT_SECRET`, `CORREOS_CLIENT_ID`,
`CORREOS_CLIENT_SECRET`, `CORREOS_TRACKPUB_CLIENT_ID`, `CORREOS_TRACKPUB_CLIENT_SECRET`; contract,
client and labeller numbers as secrets or settings (owner decides). Tracking must be usable only when its
credentials exist (optional secrets, clear failure).

## Acceptance tests (offline, fake Correos)

- Guide section 10 in full.
- Fixtures: success with several packages; HTTP 200 with validation errors; success without package
  codes (uncertain); token failure (`failed`, nothing sent); timeout and 5xx after create (`uncertain`,
  one request); cancel verified, cancel partly verified, cancel unverifiable.
- Product/method compatibility and package limits; ES/PT address rules.
- Delivered only when all packages are delivered; negative phrases are not delivery.
- The same synthetic cases as the shared contract where they apply
  (`nutralia-shipping/checks/check_sources.py` for catalogue integrity).

## Live test (owner approval, pre-production credentials)

Guide 11.3 on `pre`: probe, create a synthetic parcel, read it, print the label if possible, cancel it,
verify. Production: one real parcel the owner chooses to ship or immediately cancel, with the owner
present; check it in the Correos portal. Never send test data containing real customers.

## Risks

- A preregistration can be billable or create a real shipment: confirm with the contract.
- Duplicate parcels after an unknown result.
- Two other systems (Woo, Odoo) create Correos shipments for the same orders: agree which one creates, to
  avoid double shipping.
- Addresses and phones are personal data: classify and keep out of logs.
