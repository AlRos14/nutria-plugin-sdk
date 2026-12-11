# Brief: WordPress + WooCommerce plugin

Written 2026-11-28. Read the [authoring guide](../README.md), the [plugin inventory](../plugins-inventory.md), and
the current Woo adapter and consumers in ChatBotNutralia before starting work.

## Owner decision and phase

Moving WooCommerce out of the Host and into a plugin is the **last phase** of this plan. WooCommerce remains Host code
until the shared families are implemented, the plugin can replace the existing behavior, and all Host consumers have
migrated. Do not start a parallel Woo implementation or duplicate a tool that the Host still owns.

The final migration includes WordPress content, media, Woo catalogue and order operations, and the existing Host
consumers. The family contracts and migration plan must preserve those behaviors before the Host adapter is removed.

## Planned repository

The working name is `nutria-wordpress`, with connection ID `wordpress`. Create or select its repository when the final
phase begins. Use the current Host adapter and tools as the behavior inventory; they change over time
(`Host:src/adapters/woocommerce/`, `Host:src/ai/tools/host_contracts.py`).

## Media upload — planned for SDK 0.9

Media upload will use the SDK 0.9 artifact input contract, which is planned and is not present in SDK 0.8.0. The Host
will provide the selected artifact to the plugin; the plugin will upload it through authenticated
`POST /wp/v2/media` using a WordPress application password. The plugin must not ask the model to send file bytes or
encode them as base64 in ordinary tool arguments.

Do not expose or require a public download URL for the input file. This artifact path and the matching SDK/Host
handling must exist before implementing the media upload flow. No planned artifact field belongs in a current
manifest.

## Planned capability families

The following families are planned and are not available in the current SDK:

- `catalog.product.read` for the fixed product-card consumer.
- `orders.order.read` for customer order verification and status.

They must be released before the Woo migration uses them. Do not put a family declaration or future family fields in
an SDK 0.8.0 manifest. Until then, existing Host tools remain authoritative and the plugin must not offer duplicate
catalogue or order capabilities.

## Level-2 server operator (SDK 0.13+, ADR-0022)

ADR-0022 adds a second WordPress path that is not a capability family: a server-operator profile
for the whole WordPress installation. Declare `manifest.operator_profiles` (profile id
`wordpress-server` is the sample, not a reserved name) with the application kind/user/group/root,
git-excluded bulk paths (uploads, caches), the database, smoke checks, the supported layers
(observe/work first) and per-layer limits/windows, plus the role map. There is no command
catalogue: the agent runs binaries as its layer user and the kernel decides. The full contract and
a complete sample manifest are in [operator-profiles.md](../../operator-profiles.md); use
`check_operator_profiles` and `operator_absolute_path` in the plugin tests. WordPress content that
lives in the database is outside the git receipt; layer 1 has the application's own power
(including reading `wp-config.php`), so the output PII/secret policy and the register carry the
protection.

## Current Host behavior to preserve

The Host currently owns Woo product and order operations, including catalogue search/read, stock and availability,
brands, categories, variations, product writes, prices and discounts, images, order lookup, tracking, and order status.
The specific list is in the current Host contracts and adapters; re-read those files at the start of the final phase.

The Host uses Woo REST and WordPress REST through different paths. WordPress application-password authentication is
used for protected `wp/v2` operations; do not send Woo consumer credentials to WordPress REST
(`Host:docs/PRODUCTS.md`). The plugin has its own process and does not share the Host's store-traffic limiter. It must
bound concurrency and honor `Retry-After` (`Host:src/adapters/woocommerce/store_traffic.py`).

## Planned scope after the prerequisites

Potential WordPress work includes content and media; Woo work follows the family contracts and a reviewed migration
plan. Keep customer-facing messages on the reviewable-action path. Treat content read from WordPress as untrusted
input. Odoo remains the source of truth for Nutralia product and price data; do not add product or price writes without
an explicit business decision.

## Verify before implementation

At the start of the final phase, verify the current WordPress and Woo API endpoints, fields, permissions, pagination,
rate limits, media limits, content sanitization, stale-write strategy, idempotency support, and effects of installed
store plugins. Use the current site and official vendor documentation; do not infer live-site behavior from this brief.

When the SDK 0.9 artifact path and planned families are released, update the brief from the actual SDK and Host
contracts. For acceptance, run the section 10 offline suite, validate exact ZIP parity in the Host, and use a staging
store for owner-approved live checks.
