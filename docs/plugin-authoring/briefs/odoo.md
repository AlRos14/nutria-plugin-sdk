# Brief: Odoo plugin

Written 2026-11-27 for a session with no memory of earlier work. Read first:
[the authoring guide](../README.md); then, before touching anything Odoo:
`/home/alejandro/Proyectos/nutralia-odoo/AGENTS.md` and
`/home/alejandro/Proyectos/nutralia-gestion/docs/control/README.md` with its reading order. Their rules
apply to this work.

## Goal

Give agents authoritative reads of the company's Odoo and, later, a small set of approved operations,
through a Nutria plugin.

## Starting facts

- No Nutria plugin for Odoo exists. `/home/alejandro/Proyectos/build_odoo_plugins.sh` packages **Odoo
  addons** and has nothing to do with Nutria.
- Odoo 16 is the only source of truth (D-001); the Hub `nutralia_numbers` only transports.
- Two production instances (Nutrivip and Fire Nutrition). Shared modules keep the same version (D-089).
- Existing client code to study, not to import: `nutralia_numbers/src/channels/odoo/client.py` calls
  `POST <url>/jsonrpc` with `execute_kw` (`search_read`, `read`, `search`, `create`).
  `/home/alejandro/Proyectos/odoo_middleware` is a REST bridge (its deployment state: to verify).
- Local validation environment described in `nutralia-odoo/AGENTS.md` (Docker, database `pruebas`).

## Owner questions before code

1. Which jobs should agents do first? (The scope below is a proposal.)
2. Connect directly to Odoo, or through the Hub / middleware? Read the decisions in `nutralia-gestion`
   first and do not reopen closed ones.
3. One plugin with one connection per instance, or one install per store? Store scoping must make it
   impossible to read one company's data from the other's agents.
4. Which Odoo user and access rights the plugin uses (a dedicated, minimal user).
5. Does the Nutria instance have network access to Odoo (VPN)? To verify.

## Repository

New: `/home/alejandro/Proyectos/nutria-odoo-plugin`, branch `feat/initial`, plugin id `nutria-odoo`,
connection id `odoo` (suffix per instance if two connections). No push or install without the owner.

## Capability scope (proposal)

### Phase 1: reads

| Capability | Likely Odoo area (verify models and fields) | Output class |
|---|---|---|
| `odoo.instance.read` (health, version, rights) | — | non_personal |
| `odoo.products.search`, `odoo.products.read` | product templates and variants, SKU, EAN | business_resource_identifier / non_personal; costs are internal |
| `odoo.stock.read` (on hand, forecast, lots and expiry) | stock quants and lots | non_personal |
| `odoo.sales.search`, `odoo.sales.read` | sale orders and lines | personal_identifier for partners |
| `odoo.deliveries.search`, `odoo.deliveries.read` | pickings, carrier tracking | personal_identifier |
| `odoo.purchases.search`, `odoo.purchases.read` | purchase orders | personal / business |
| `odoo.invoices.search`, `odoo.invoices.read` | invoices and payment state | personal_content |
| `odoo.partners.search` | contacts | personal_identifier |

**No generic capability** such as "run any model method", free domain expressions or free field lists:
the contract must state what is read and its data class. No `public_customer` at first.

### Phase 2: effects (prepared, approved, `idempotency_key`)

Start with at most two, chosen by the owner. Candidates:

| Capability | Receipt | Basis |
|---|---|---|
| `odoo.record.note.add` (internal note on one allowed document) | `odoo.note.created` | `confirmed_mutation` |
| `odoo.activity.create` (task for a person) | `odoo.activity.created` | `verified_readback` |
| `odoo.sales.draft_create` (quotation, never confirmed) | `odoo.sale_draft.created` | `verified_readback` |
| `odoo.purchases.draft_create` (request for quotation, never sent) | `odoo.purchase_draft.created` | `verified_readback` |

Excluded unless the owner decides otherwise: confirming orders, validating pickings or inventory,
posting or cancelling invoices, payments, deletes, anything that makes Odoo send mail to a customer or
supplier, any change to historical accounting documents.

Domains: `products`, `orders`, `external` (no `odoo` domain exists).

## External API facts: to verify against the official Odoo 16 documentation and the local instance

- Authentication (`common` service), API keys versus passwords, session or uid caching.
- Exact method signatures, context (company, language, timezone) and pagination.
- Models and field names, **including custom `nutralia_*` modules and OCA modules**; read them from
  `nutralia-odoo` and `fields_get` on the local instance. Do not assume stock Odoo.
- Transaction behaviour: whether one RPC call is atomic, and that several calls are not.
- Side effects of `create`/`write` (automations, followers, e-mail, webhooks of
  `nutralia_webhook_bridge`).
- Idempotency: assume none. Use a local ledger plus a reference stored in a field you can search; if no
  suitable field exists, a small Odoo addon may be needed (that is an `nutralia-odoo` change with its
  own rules).
- Error shapes: a JSON-RPC error inside HTTP 200 is a failure; a timeout after a write is unknown.

Secrets: `NUTRIA_ODOO_<INSTANCE>_USER`, `NUTRIA_ODOO_<INSTANCE>_API_KEY`; URL and database are settings.
Never copy credentials from other projects.

## Acceptance tests

- Offline suite from guide section 10 with a fake JSON-RPC transport shaped from real local responses
  (synthetic data).
- Allow-list test: the client can only call the models and methods the capabilities need.
- Company isolation test.
- Costs and margins never appear in a capability offered beyond internal audiences.
- Effects: error inside a 200, timeout before and after send, duplicate key, reconciliation by
  reference, readback mismatch.
- Integration against the **local** Docker instance, checking the records actually created (required by
  `nutralia-odoo/AGENTS.md`). If Docker is unavailable, say so; do not call the work done.

## Live test (owner approval)

Local instance first, completely. Then production **reads only**, with a user that has no write rights;
compare ten records with the Odoo UI. Enable effects on production only after explicit approval, one
test document at a time, and archive or cancel it by hand afterwards. Follow the production rules in
`nutralia-odoo/AGENTS.md` and write the diary entry it requires.

## Risks

- Production ERP with accounting and stock: a wrong write is expensive; read-only first.
- Personal data volume: bounded pages, minimal fields.
- Custom modules change field meaning; pin what you verified and fail loudly on unknown fields.
- Overlap with Host Woo tools and the Hub synchronisation: for each data item state which system the
  agent should ask.
