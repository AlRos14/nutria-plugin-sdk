# Plugin inventory

Snapshot of 2026-11-27, read from local checkouts. Nothing was checked on a production instance:
"installed" means the copy in `Host:agents/shared/plugins/` of the local ChatBotNutralia checkout.
"Manifest OK on 0.8.0" means `PluginManifest` of this SDK accepted that `plugin.json`; plugin test
suites were **not** run. Guide: [README.md](README.md).

## Nutria plugins

| Plugin | Newest source seen | `main` | Installed | SDK declared / locked | 0.8.0 manifest | ZIP in `Host:dist/plugins` |
|---|---|---|---|---|---|---|
| `mrw-shipping` | 0.8.9-beta (`fix/n-confirm-receipt`) | 0.7.11-beta | 0.8.9-beta | `>=0.6.1` / 0.6.1 | OK | 0.8.4-beta, **rejected by 0.8.0** |
| `nutria-email` | 0.9.2 (`codex/contract-vnext`) | 0.8.6 | 0.9.2 | **broken**: `pyproject.toml` is empty and `uv.lock` is a 52-byte stub | OK | 0.9.2 |
| `nutria-whatsapp-wacli` | 0.5.2 (`work/r72-sync-liveness`) | 0.3.17 | 0.5.2 | `>=0.6.1` / 0.6.1 | OK | 0.5.1 |
| `trello-workspace` | 0.3.1-beta (`codex/contract-vnext`) | 0.2.4-beta | 0.3.1-beta | `>=0.6.1` / 0.6.1 | OK | 0.3.1-beta |

All four are `remote_mcp` (packaged stdio server), schema 6.0, repositories under
`github.com/AlRos14/`. `main` is far behind in every case: **branch from the newest source branch, and
confirm that with the owner.** The Host pins `nutria-plugin>=0.8.0,<0.9`.

### mrw-shipping

- Checkouts: `/home/alejandro/Proyectos/mrw-shipping-plugin` (on an older branch, 0.8.6-beta; that
  version is rejected by SDK 0.8.0) and `/home/alejandro/Proyectos/_worktrees/mrw-n` (newest).
- Purpose: MRW Spain parcels. Gateway (search, confirmation), TrackingServices SOAP, SAGEC SOAP.
- Reads: `mrw.shipments.search`, `mrw.shipments.status`, `mrw.shipments.pending_confirmation`,
  `mrw.gateway.capabilities`, `mrw.operations.inspect`, `mrw.operations.reconcile`, `mrw.labels.read`,
  `mrw.points.read` (the only public one).
- Effects (prepared): `mrw.shipments.create` (`confirmed_mutation`), `mrw.shipments.confirm`
  (`verified_readback`), `mrw.shipments.create_and_confirm` (`verified_readback`),
  `mrw.shipments.cancel` (`confirmed_mutation`).
- Secrets: gateway key plus SAGEC account fields; settings include `environment` and parcel defaults.
- Known gaps: failure paths of create and confirm return no `operation_facts`; a non-success SAGEC
  answer is reported `failed`; no local idempotency ledger for SAGEC creation; `get_label` reports
  availability and size, delivers no file; public tracking withdrawn pending a safe design; README
  describes 0.7.9; lock behind the Host SDK; the ZIP in `Host:dist/plugins` is stale.

### nutria-email

- Checkout: `/home/alejandro/Proyectos/nutria-email`. One shop mailbox over IMAP/SMTP, SQLite state.
- Reads: `email.triage.new`, `email.message.recent`, `email.message.search`, `email.message.read`,
  `email.reply.prepare`, `email.message.classify`, `email.stats.read`, `email.whitelist.read`,
  `email.blacklist.read`, `email.sent.list`.
- Internal writes: `email.message.archive`, `email.message.ignore`; admin-only list changes and
  `email.sent.purge`.
- Delivery (host-only, reviewable actions `email-notification`, `email-new`, `email-reply`):
  `email.send.notification`, `email.send.new`, `email.send.reply` (`provider_outcome`).
- Admin extension `email-audit` (Host has a dedicated provider for it). No public audience.
- **Broken repository state:** commit `b982192` (0.9.2) emptied `pyproject.toml` (615 bytes before) and
  reduced `uv.lock` to its header, so the CI commands cannot work. A state database
  `mcp_server/.state/emails.db` is tracked in git (its tables were empty when counted).
- Known gaps (read from `mcp_server/server.py`, not reproduced): send failures return a plain string with
  no facts (Host cannot tell definite failure from ambiguity); `server.quit()` sits in the same `try` as
  `send_message`, so an error after acceptance is recorded as failed; a failed key later answers
  "in progress"; single mailbox; no inbound events; no human-reply detection (`plugin:docs/roadmap.md` in that
  repository); the Host rewrites some triage signal kinds for connection `email`.

### nutria-whatsapp-wacli

- Checkouts: `/home/alejandro/Proyectos/nutria-whatsapp-wacli-source` (0.5.1) and
  `/home/alejandro/Proyectos/_worktrees/wacli-r72` (0.5.2). WhatsApp through the `wacli` binary.
- Reads: `whatsapp.auth.status`, `whatsapp.message.latest`, `whatsapp.message.recent`,
  `whatsapp.message.search`, `whatsapp.message.read`, `whatsapp.reply.prepare`, `whatsapp.chat.context`,
  `whatsapp.chat.list`, `whatsapp.audit.list`, `whatsapp.ownership.list`, `whatsapp.ownership.read`.
  Four are public and contact-scoped (recent, search, read, chat context).
- Effects: `whatsapp.chat.mark_read` (model); host-only `whatsapp.send.text`, `whatsapp.reply.send`,
  `whatsapp.send.file`, `whatsapp.send.voice`, `whatsapp.send.sticker`; admin auth, sync and ownership
  operations. Two reviewable actions (`whatsapp-text`, `whatsapp-text-reply`).
- Optional secret `NUTRIA_EVENT_WEBHOOK_SECRET`; posts inbound events with ownership. Admin: three table
  extensions and one login flow.
- Known gaps: imports the Host secret cache (boundary violation); needs `wacli` and a managed sync
  supervisor outside the ZIP; file, voice and sticker sends have no reviewable action (how the Host
  invokes them: to verify).

### trello-workspace

- Checkout: `/home/alejandro/Proyectos/trello-workspace-plugin`. Trello REST.
- Reads: `trello.boards.read`, `trello.lists.read`, `trello.members.read`, `trello.cards.list`,
  `trello.cards.read`, `trello.cards.inspect`, `trello.labels.read`.
- Prepared effects: card create/update/move/assign/comment/archive/complete, list create/rename, label
  create/add/remove (`confirmed_mutation`, or `verified_readback` for move, archive, complete, rename).
- Host-only `trello.cards.delete`: no reviewable action and no preview, so nothing seen in the manifest
  lets an agent request it (to verify).
- Secrets `TRELLO_API_KEY`, `TRELLO_TOKEN`.
- Known gaps: lock behind the Host SDK; `main` behind.

## Not Nutria plugins (often confused)

| Thing | What it is |
|---|---|
| WooCommerce integration | **Host code**, not a plugin: `Host:src/adapters/woocommerce/` plus product/order tools (`Host:src/ai/tools/host_contracts.py`). Commit `d99dcd46` moved product operations to REST (`wc/v3`); orders still call the WooCommerce MCP ability names in `Host:src/adapters/woocommerce/mcp_client.py` (whether the live store serves them: to verify) |
| `/home/alejandro/Proyectos/build_odoo_plugins.sh` (alias `build-nutralia-odoo-plugins.sh`) | Packages **Odoo 16 addons** (every installable `__manifest__.py` in the workspace) into `odoo-installable-files/`. It currently holds `customer_entity_selector`, `nutralia_webhook_bridge`, `shipping_shipment_delivery`, `stock_lot_delivery_filter`. No Nutria plugin for Odoo exists |
| `nutralia-plugins/` | **WordPress/WooCommerce PHP plugins** (B2B bridge, pricing and coupons, order statuses, privacy rights and others), built into `wordpress-installable-files/` |
| `NutriaWC` | WordPress plugin with the chat widget |
| `woocommerce-mrw-integration`, `odoo-shipping-shipment-delivery` | store/ERP shipping integrations with MRW and **Correos** implementations; reference for the Correos plugin |
| `nutralia-shipping` | shared shipping contracts; records the decision "one Nutria plugin per carrier" |
| `examples/my-first-plugin` (this repository) | scaffold example, not deployed |
