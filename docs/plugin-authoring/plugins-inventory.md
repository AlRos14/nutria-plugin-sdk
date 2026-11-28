# Plugin inventory

Snapshot of 2026-11-28. The source of each plugin is now its `main` branch and its matching tag. The local Host plugin
manifests are read from `Host:agents/shared/plugins/`; the WhatsApp preproduction install is noted separately. Guide:
[README.md](README.md).

## Nutria plugins

| Plugin | `main` and tag | Host local install | Preproduction | SDK lock and CI |
|---|---|---|---|---|
| `mrw-shipping` | `0.8.9-beta` (`v0.8.9-beta`) | `0.8.9-beta` | — | `nutria-plugin>=0.8.0,<0.9`, lock 0.8.0; CI green |
| `nutria-email` | `0.9.2` (`v0.9.2`) | `0.9.2` | — | `nutria-plugin>=0.8.0,<0.9`, lock 0.8.0; CI green |
| `nutria-whatsapp-wacli` | `0.5.3` (`v0.5.3`) | `0.5.3` | `0.5.3` installed 2026-11-28 | `nutria-plugin>=0.8.0,<0.9`, lock 0.8.0; CI green |
| `trello-workspace` | `0.3.1-beta` (`v0.3.1-beta`) | `0.3.1-beta` | — | `nutria-plugin>=0.8.0,<0.9`, lock 0.8.0; CI green |

The WhatsApp PR #4 change reads its secret only from the environment, removes the Host import, and adds a guard test.
Installed in preproduction and merged to `main` with tag `v0.5.3`. A long-lived plugin process keeps the old code
after a replacement: the API had to be restarted. Use `main` as the source for new plugin work.

Plugin CI validates, tests, lints and packs. CI no longer uploads packed ZIPs to GitHub. All four repositories ignore
`.state/`; the email state database and Trello idempotency ledger are no longer tracked.

## Distribution and repository repairs

`Host:dist/plugins/` now contains rebuilt ZIPs with `SHA256SUMS`; older ZIPs are under
`Host:dist/plugins/previous/`. The MRW, email, and Trello ZIPs were rebuilt from their current tags. The active
checksums cover `mrw-shipping-0.8.9-beta.zip`, `nutria-email-0.9.2.zip`,
`nutria-whatsapp-wacli-0.5.3.zip`, and `trello-workspace-0.3.1-beta.zip`. All four, WhatsApp 0.5.3 included, are built from their
tags.

The `nutria-email` repository is repaired: `pyproject.toml` and `uv.lock` are restored, its SDK lock is 0.8.0, and
local state is no longer tracked. Trello's `.state` ledger was removed from Git. These are completed repairs, not
open repository gaps.

All four are `remote_mcp` plugins with schema 6.0. The Host pins `nutria-plugin>=0.8.0,<0.9`.

### `mrw-shipping`

- Purpose: MRW Spain parcels using the gateway, TrackingServices SOAP and SAGEC SOAP.
- Reads: shipment search/status, pending confirmation, gateway capabilities, operation inspect/reconcile, labels and
  delivery points. Public audience is limited to the points lookup.
- Prepared effects: create, confirm, create-and-confirm, and cancel.
- Secrets: gateway and SAGEC credentials; settings include the environment and parcel defaults.
- **Known gaps checked against `MRW:mcp_server/server.py` and `MRW:plugin.json`:** some read arguments are present in
  the MCP function but absent from manifest inputs, including the recipient-name argument for `find_shipments`; the
  SAGEC create error path and gateway confirm error path return summaries without `operation_facts`; SAGEC creation
  has no local idempotency ledger; and `get_label` reports availability and size but does not return the PDF to the
  Host.

### `nutria-email`

- Purpose: one shop mailbox over IMAP/SMTP with SQLite state.
- Reads: inbox triage, recent/search/read, reply preparation, classification, statistics, allow/block lists, and sent
  message listing. Internal writes archive/ignore messages; administrative writes manage lists and sent records.
- Delivery: host-only reviewable actions for notification, new mail, and reply.
- Admin extension: `email-audit`. No public audience.
- **Known gaps checked against `Host:agents/shared/plugins/nutria-email/mcp_server/server.py`:** send failure paths
  return error strings without `operation_facts`; `server.quit()` remains in the same error-handling path as
  `send_message`, so an error after relay acceptance can be reported as a send failure. The plugin still has one
  mailbox and no inbound event or human-reply detection.

### `nutria-whatsapp-wacli`

- Purpose: WhatsApp through the `wacli` binary, with sync state and an external supervisor.
- The PR #4 preproduction package no longer imports Host internals; it reads the declared secret from the environment
  and includes a guard test.
- The `wacli` binary and managed sync supervisor are provided outside the plugin ZIP. Configure one sync supervisor
  per store.
- **Known gaps:** the manifest has reviewable actions for text and reply only. File, voice and sticker send
  capabilities remain host-only without matching reviewable-action contracts; Host invocation of those paths still
  needs confirmation (`Host:agents/shared/plugins/nutria-whatsapp-wacli/plugin.json`).

### `trello-workspace`

- Purpose: Trello REST reads and prepared card/list/label operations.
- Secrets: `TRELLO_API_KEY`, `TRELLO_TOKEN`.
- **Known gap checked against `Host:agents/shared/plugins/trello-workspace/plugin.json`:** `trello.cards.delete` is
  host-only and has no reviewable action or admin flow that provides an invocation path; it is not callable by the
  model.

## Not Nutria plugins (often confused)

| Thing | What it is |
|---|---|
| WooCommerce integration | **Host code**, not a plugin: `Host:src/adapters/woocommerce/` plus product/order tools in `Host:src/ai/tools/host_contracts.py`. |
| `/home/alejandro/Proyectos/build_odoo_plugins.sh` (`build-nutralia-odoo-plugins.sh`) | Packages Odoo 16 addons into `odoo-installable-files/`; it does not create Nutria plugins. |
| `nutralia-plugins/` | WordPress/WooCommerce PHP plugins, built into `wordpress-installable-files/`. |
| `NutriaWC` | WordPress plugin with the chat widget. |
| `woocommerce-mrw-integration`, `odoo-shipping-shipment-delivery` | Store/ERP shipping integrations with MRW and Correos implementations. |
| `nutralia-shipping` | Shared shipping contracts and the planned shipping kit; one Nutria plugin per carrier. |
| `examples/my-first-plugin` (this repository) | Scaffold example, not deployed. |
