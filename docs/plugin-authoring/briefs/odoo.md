# Brief: Odoo plugin

Written 2026-11-28. Read the [authoring guide](../README.md),
`/home/alejandro/Proyectos/nutralia-odoo/AGENTS.md`, and the reading order in
`/home/alejandro/Proyectos/nutralia-gestion/docs/control/README.md` before Odoo work.

## Owner decisions

- Connect directly to each Odoo instance over XML-RPC or JSON-RPC. Do not route the plugin through
  `odoo_middleware`.
- Use a dedicated, least-privilege integration user for each store. Never share one store's credentials or access
  across the Nutrivip and Fire instances.
- Start with a read-only inventory of installed modules. Historical accounting documents are never writable.

## First step: read-only module inventory

Before choosing capabilities, read each store's installed-module list from `ir.module.module`. Produce an inventory
grouped by business area:

- catalogue and product data;
- stock and inventory;
- purchases;
- sales;
- accounting;
- point of sale;
- custom `nutralia_*` modules and other relevant local modules.

For each area, identify which modules and versions are installed, what business functions they provide, and which
records are safe to expose as bounded reads. Use this inventory to propose the first plugin scope for owner review.
Do not treat a standard Odoo model as proof that a local module uses the standard field meanings.

The first plugin connection must not create, update, delete, post or validate records. In particular, posted
historical invoices, credit notes, payments and other historical accounting documents remain read-only in every
phase.

## Connection model

Call Odoo directly with the integration user's credentials. Keep the instance URL, database and per-store connection
details scoped to that store. Use narrowly allowlisted models, methods and fields; do not expose arbitrary model
methods, free-form domains or free-form field selection to the agent.

After the module inventory is reviewed, add only typed capabilities for the approved functions. Keep reads bounded
and paginated. Any later write needs the normal prepared-action, idempotency, operation-facts and reconciliation
contract, and must be outside historical accounting records.

The current SDK has no `odoo` or `erp` domain. Use a current allowed domain such as `products`, `orders` or `external`
when it accurately describes a capability. A future `erp` domain is planned, not available in schema 6.0; do not add
it to a current manifest.

## Level-2 UNIX server operator (SDK 0.16+, phase 4.6)

A later phase may declare `manifest.operator_profiles` for a generic UNIX server operator: the
optional `workspace_root` (absolute non-root or `null`), retained bulk paths, layer-2 services,
service and login-page smoke checks, independent supported layers (`0..3` are independent
identity templates, never cumulative) and per-layer limits/windows. There is no application
kind/user/group or database field in the SDK or profile, and no required website, git, SQL or
PHP stack. The profile is the common shell/files operator; Odoo-specific module updates and
database work stay in the application domain outside it. Follow
[unix-operator.md](../../unix-operator.md) when that phase starts; it does not change the
read-only inventory described here.

## Store access

Create or configure one integration user per Odoo store with only the groups and record access required by the
reviewed capability set. Check the effective permissions through the plugin connection and verify that one store's
user cannot read the other store's records. Do not copy credentials from another project or use the middleware's
credentials.

## Planned repository and validation

The proposed plugin ID is `nutria-odoo`, with a connection per store. Select the repository and exact connection
layout after the inventory and access design are reviewed.

Use offline tests with synthetic Odoo responses for model/method allowlists, pagination, company isolation, and
permission failures. Before any real read, test against the local Docker instance described in
`nutralia-odoo/AGENTS.md`. Production validation starts with a user that has no write rights and compares a small
approved sample with the Odoo UI. Any production effect requires separate explicit approval and may not modify
historical accounting documents.
