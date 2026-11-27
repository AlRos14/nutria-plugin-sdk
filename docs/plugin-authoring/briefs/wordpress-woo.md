# Brief: WordPress + WooCommerce plugin

Written 2026-11-27 for a session with no memory of earlier work. Read first:
[the authoring guide](../README.md) and [the inventory](../plugins-inventory.md).

## Goal

"Extend Woo into WordPress+Woo": let agents work on the store's WordPress content and on the Woo
operations the Host does not offer today, as a Nutria plugin.

## The fact that shapes this work

**WooCommerce is not a plugin today. It is Host code.** Adapters in `Host:src/adapters/woocommerce/`,
tools declared in `Host:src/ai/tools/host_contracts.py`. Commit `d99dcd46` routes product operations
through REST; order operations still call the WooCommerce MCP ability names
(`Host:src/adapters/woocommerce/mcp_client.py`).

Tools the Host already has (do **not** duplicate them): product search, read, inspect, availability,
brands, categories, attributes, variations, catalogue export, create and update products, descriptions,
prices and discounts (single and batch), stock, images, status; `list_recent_orders`, `get_order_info`,
`get_shipping_tracking`, `update_order_status`; store statistics and product margin. Re-read the file:
the list changes.

## Decision the owner must take before code

| Option | Meaning |
|---|---|
| **1 (recommended)** | New plugin adds only what the Host lacks (WordPress content; missing Woo areas). Woo core stays in the Host |
| 2 | Move Woo out of the Host into the plugin. Large Host refactor (product advisor, customer service and order verification depend on it); needs its own plan |

This brief assumes option 1. Stop and ask if the owner wants option 2.

## Repository

- New repository, suggested `/home/alejandro/Proyectos/wordpress-woo-plugin`, branch
  `feat/initial`. Remote name and visibility: owner decides.
- Plugin id `nutria-wordpress`, connection id `wordpress`. Not related to `NutriaWC` (chat widget) or to
  the PHP plugins in `nutralia-plugins/`.
- `git init`, copy the layout of guide section 2; no push without the owner.

## Capability scope (proposal; confirm the Woo list with the owner)

### Phase 1: reads

| Capability | Data class of output |
|---|---|
| `wordpress.site.read` (health, which APIs and permissions exist) | non_personal |
| `wordpress.content.search`, `wordpress.content.read` (posts and pages, any status the account may see) | non_personal; drafts may hold personal text → `personal_content` |
| `wordpress.media.search` | non_personal |
| `wordpress.taxonomy.read` | non_personal |
| `wordpress.coupons.read` | business_resource_identifier / non_personal; check for e-mail restrictions → personal |
| `wordpress.orders.notes.read`, `wordpress.orders.refunds.read` | personal_content |

All internal audiences. No `public_customer` in the first release.

### Phase 2: effects (all prepared, approval required, `idempotency_key`)

| Capability | Receipt | Basis |
|---|---|---|
| `wordpress.content.create_draft` | `wordpress.content.created` | `verified_readback` |
| `wordpress.content.update` | `wordpress.content.updated` | `verified_readback`, with state fingerprint |
| `wordpress.content.publish` (separate from editing) | `wordpress.content.published` | `verified_readback`, with state fingerprint |
| `wordpress.media.upload` | `wordpress.media.uploaded` | `confirmed_mutation` |
| `wordpress.coupons.create` | `wordpress.coupon.created` | `verified_readback` |
| `wordpress.coupons.disable` | `wordpress.coupon.disabled` | `verified_readback` |
| `wordpress.orders.note.add` (internal note only) | `wordpress.order_note.created` | `confirmed_mutation` |

Excluded unless the owner asks: deletes, refunds (money), customer-visible order notes (a message to a
person belongs to the reviewable-action path), users, site settings, plugin or theme management.

Domains: `products`, `orders` or `external` (closed list; there is no `content` domain, content goes to
`external`).

## External API facts

Observed in Host code (still verify against official docs and the real site):

- Woo REST base `/wp-json/wc/v3`; WordPress REST `/wp-json/wp/v2/…` (`product`, `posts`, `pwb-brand`).
- Woo REST uses consumer key/secret; protected `wp/v2` reads use a WordPress application password.
  Consumer credentials are never sent to `wp/v2` (`Host:docs/PRODUCTS.md`).
- The Host limits store traffic (concurrency, `Retry-After`):
  `Host:src/adapters/woocommerce/store_traffic.py`. A plugin has its own process and does **not** share
  that limiter: set a conservative concurrency and honour `Retry-After`.

To verify against the official WordPress and WooCommerce documentation (do not guess):

- endpoints, fields, pagination and permissions for pages, media upload, taxonomies, coupons, order
  notes and refunds;
- minimal role/capabilities for the application password; whether the Woo key can be read-only;
- which field exposes a version for stale detection (modification timestamps) and whether the API
  supports conditional writes; assume it does not until proven;
- whether any create endpoint accepts an idempotency token. Assume none: use a local ledger and a
  client marker you can search for;
- how content HTML is sanitised on write (the readback may differ from what was sent: compare
  normalised content and report mismatches);
- effects of the installed store plugins on save (SEO, cache, webhooks to the Hub);
- WAF or rate limits in front of the live site.

Secrets: `WORDPRESS_URL` is a setting; `WORDPRESS_APP_USER`, `WORDPRESS_APP_PASSWORD`,
`NUTRIA_WP_WC_KEY`, `NUTRIA_WP_WC_SECRET`. Use plugin-specific names: the Host already reads `WC_*` and
`WC_MCP_*` environment variables, and a secret falls back to the environment by name.

## Acceptance tests (offline, fake WordPress)

- Everything in guide section 10.
- Pagination and truncation stated; permission errors are not empty results.
- Update and publish refuse when the content changed after the preview.
- Publishing is impossible through create or update (status is not a free argument there).
- Timeout after a create: `uncertain`; reconciliation by marker finds or does not find it; no second
  create.
- Media upload validates type and size; refuses remote URLs pointing to private addresses if URL input
  is offered.
- No capability overlaps a Host tool name or purpose.

## Live test (owner approval; a staging copy of the store if one exists)

Guide 11.3, plus: create a draft, check it in wp-admin, edit it, change it by hand between preview and
approval (expect stale refusal), publish a test page and unpublish it by hand, create and disable a
test coupon that cannot be used by customers, add an internal note to a test order. Confirm the Host's
own Woo tools still work.

## Risks

- Publishing and coupons are public and financial: approval, narrow arguments, expiry mandatory on
  coupons.
- Two writers (Host Woo tools and the plugin) on the same store: keep scopes disjoint.
- Content read from the site is untrusted input for the agent.
- Odoo is the source of truth for business data in Nutralia (`nutralia-odoo` decision D-001): ask before
  adding any product or price write.
